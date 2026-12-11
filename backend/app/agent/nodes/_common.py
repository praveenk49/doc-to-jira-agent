import functools
import logging
from collections.abc import Awaitable, Callable

from app.jira.gateway import JiraError
from app.llm.groq import LlmError
from app.parsing.extractors import UnsupportedDocument

log = logging.getLogger("app.agent")

EXPECTED_ERRORS = (LlmError, JiraError, UnsupportedDocument)


def emit(label: str) -> None:
    """Send a progress line to the UI (LangGraph 'custom' stream). No-op outside a stream."""
    try:
        from langgraph.config import get_stream_writer

        get_stream_writer()({"step": label})
    except Exception:  # noqa: BLE001 - progress is best-effort
        pass


def guarded(fn: Callable[[dict], Awaitable[dict]]) -> Callable[[dict], Awaitable[dict]]:
    """Turn expected failures into {'error': ...} so the graph can route to `respond`."""

    @functools.wraps(fn)
    async def wrapper(state: dict) -> dict:
        try:
            return await fn(state)
        except EXPECTED_ERRORS as e:
            log.warning("%s failed: %s", fn.__name__, e)
            return {"error": str(e)}

    return wrapper


def estimate_tokens(text: str) -> int:
    return len(text) // 4
