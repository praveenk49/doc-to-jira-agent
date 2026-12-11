import groq
import httpx
import pytest
from langchain_core.messages import HumanMessage

from app.llm.groq import AllKeysExhausted, GroqKeyPool, RequestTooLarge


def _error(cls, status: int, headers: dict | None = None):
    response = httpx.Response(status, request=httpx.Request("POST", "https://api.groq.com"), headers=headers or {})
    return cls("error", response=response, body=None)


class FakeReply:
    def __init__(self, content: str) -> None:
        self.content = content


class FakeModel:
    def __init__(self, key: str, behaviour: dict, calls: list) -> None:
        self.key, self.behaviour, self.calls = key, behaviour, calls

    async def ainvoke(self, messages):
        self.calls.append(self.key)
        outcome = self.behaviour.get(self.key, "ok")
        if isinstance(outcome, Exception):
            raise outcome
        return FakeReply(f"reply from {self.key}")


class Clock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


def make_pool(keys, behaviour, clock=None):
    calls: list[str] = []
    pool = GroqKeyPool(
        keys, "m", model_factory=lambda k: FakeModel(k, behaviour, calls), clock=clock or Clock()
    )
    return pool, calls


MSG = [HumanMessage("hi")]


async def test_uses_first_key_when_it_works():
    pool, calls = make_pool(["a", "b"], {})
    assert await pool.text(MSG) == "reply from a"
    assert calls == ["a"]


async def test_rate_limited_key_fails_over_and_stays_benched():
    clock = Clock()
    pool, calls = make_pool(["a", "b"], {"a": _error(groq.RateLimitError, 429, {"retry-after": "30"})}, clock)

    assert await pool.text(MSG) == "reply from b"
    assert await pool.text(MSG) == "reply from b"
    assert calls == ["a", "b", "b"]  # a is not retried while benched

    clock.now += 31
    pool._current = 0  # a's turn again once its cooldown has passed
    await pool.text(MSG)
    assert calls[-2:] == ["a", "b"]  # a is tried again (still limited here), then b


async def test_invalid_key_is_dropped():
    pool, calls = make_pool(["a", "b"], {"a": _error(groq.AuthenticationError, 401)})
    assert await pool.text(MSG) == "reply from b"
    assert pool.status()["invalid"] == 1


async def test_413_is_raised_without_trying_other_keys():
    pool, calls = make_pool(["a", "b"], {"a": _error(groq.APIStatusError, 413)})
    with pytest.raises(RequestTooLarge):
        await pool.text(MSG)
    assert calls == ["a"]


async def test_all_keys_limited_reports_retry_time_without_waiting():
    behaviour = {
        "a": _error(groq.RateLimitError, 429, {"retry-after": "20"}),
        "b": _error(groq.RateLimitError, 429, {"retry-after": "5"}),
    }
    pool, _ = make_pool(["a", "b"], behaviour)
    with pytest.raises(AllKeysExhausted) as info:
        await pool.text(MSG)
    assert info.value.retry_in == pytest.approx(5)


async def test_all_keys_invalid():
    behaviour = {"a": _error(groq.AuthenticationError, 401)}
    pool, _ = make_pool(["a"], behaviour)
    with pytest.raises(AllKeysExhausted) as info:
        await pool.text(MSG)
    assert info.value.retry_in is None
