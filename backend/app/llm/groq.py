"""Groq access through a pool of API keys.

Failover rules:
- 429 (rate/usage limit reached): bench that key until its `retry-after` passes, try the next key.
- 401/403 (invalid or revoked key): drop the key for the life of the process, try the next key.
- 413 (request too large): raise RequestTooLarge at once. Another key cannot make the request
  smaller; the caller must send less.
- Anything else: raise as-is.

There is no sleeping or waiting anywhere. When every key is benched, AllKeysExhausted says how
long until the first one is usable again and the user decides whether to retry.

Note: Groq limits are per organisation. Keys from the same organisation share one limit, so
failing over between them does not add capacity.
"""

from __future__ import annotations

import logging
import time
from collections.abc import Awaitable, Callable, Sequence
from functools import lru_cache
from typing import Any, Protocol, TypeVar

import groq
from langchain_core.messages import BaseMessage
from langchain_groq import ChatGroq
from pydantic import BaseModel

from app.config import get_settings

log = logging.getLogger(__name__)

T = TypeVar("T", bound=BaseModel)

DEFAULT_COOLDOWN_SECONDS = 60.0


class LlmError(Exception):
    """Base for LLM failures the agent reports to the user."""


class RequestTooLarge(LlmError):
    def __init__(self) -> None:
        super().__init__("The request to Groq was too large (HTTP 413). The document must be condensed further.")


class AllKeysExhausted(LlmError):
    def __init__(self, retry_in: float | None) -> None:
        self.retry_in = retry_in
        if retry_in is None:
            msg = "No usable Groq API key: every key was rejected as invalid."
        else:
            msg = f"All Groq API keys have reached their limit. Try again in about {max(1, round(retry_in))} seconds."
        super().__init__(msg)


class Llm(Protocol):
    """What the agent needs from a language model. Tests pass a fake with these two methods."""

    async def structured(self, schema: type[T], messages: Sequence[BaseMessage]) -> T: ...

    async def text(self, messages: Sequence[BaseMessage]) -> str: ...


def _retry_after(error: groq.APIStatusError) -> float:
    headers = getattr(error.response, "headers", None) or {}
    value = headers.get("retry-after")
    try:
        return float(value) if value is not None else DEFAULT_COOLDOWN_SECONDS
    except ValueError:
        return DEFAULT_COOLDOWN_SECONDS


class GroqKeyPool:
    def __init__(
        self,
        keys: Sequence[str],
        model: str,
        *,
        model_factory: Callable[[str], Any] | None = None,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        if not keys:
            raise ValueError("At least one Groq API key is required (GROQ_API_KEYS in .env).")
        self._keys = list(keys)
        self._model_name = model
        self._factory = model_factory or self._chat_groq
        self._clock = clock
        self._models: dict[int, Any] = {}
        self._benched_until: dict[int, float] = {}
        self._dead: set[int] = set()
        self._current = 0

    def _chat_groq(self, key: str) -> ChatGroq:
        return ChatGroq(model=self._model_name, api_key=key, temperature=0, max_retries=0)

    def _model(self, index: int) -> Any:
        if index not in self._models:
            self._models[index] = self._factory(self._keys[index])
        return self._models[index]

    @property
    def size(self) -> int:
        return len(self._keys)

    def status(self) -> dict[str, int]:
        now = self._clock()
        benched = sum(1 for i, until in self._benched_until.items() if until > now and i not in self._dead)
        return {"keys": len(self._keys), "invalid": len(self._dead), "rate_limited": benched}

    async def _run(self, call: Callable[[Any], Awaitable[Any]]) -> Any:
        n = len(self._keys)
        for offset in range(n):
            index = (self._current + offset) % n
            if index in self._dead or self._benched_until.get(index, 0.0) > self._clock():
                continue
            try:
                result = await call(self._model(index))
            except groq.RateLimitError as e:
                cooldown = _retry_after(e)
                self._benched_until[index] = self._clock() + cooldown
                log.warning("Groq key #%d hit its limit; benched for %.0fs, trying next key", index + 1, cooldown)
                continue
            except (groq.AuthenticationError, groq.PermissionDeniedError):
                self._dead.add(index)
                log.warning("Groq key #%d was rejected (invalid or revoked); removed from the pool", index + 1)
                continue
            except groq.APIStatusError as e:
                if e.status_code == 413:
                    raise RequestTooLarge() from e
                raise
            self._current = index
            return result

        alive = [i for i in range(n) if i not in self._dead]
        if not alive:
            raise AllKeysExhausted(None)
        now = self._clock()
        raise AllKeysExhausted(min(self._benched_until.get(i, now) for i in alive) - now)

    async def structured(self, schema: type[T], messages: Sequence[BaseMessage]) -> T:
        return await self._run(lambda m: m.with_structured_output(schema).ainvoke(list(messages)))

    async def text(self, messages: Sequence[BaseMessage]) -> str:
        reply = await self._run(lambda m: m.ainvoke(list(messages)))
        return str(reply.content)


@lru_cache
def get_llm_pool() -> GroqKeyPool:
    s = get_settings()
    return GroqKeyPool(s.groq_keys, s.groq_model)
