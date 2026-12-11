"""Chat endpoints. Each uploaded document starts a thread; the agent's progress, pauses
(question / review) and result stream back as Server-Sent Events:

    event: thread     {"thread_id": ...}
    event: step       {"label": "Reading report.pdf"}
    event: interrupt  {...question or review payload...}
    event: done       {"outcome", "result", "issue_key", "issue_url"}
    event: error      {"message": ...}
"""

import json
import logging
import uuid
from collections.abc import AsyncIterator
from typing import Any

from fastapi import APIRouter, HTTPException, Request
from langgraph.types import Command
from pydantic import BaseModel, Field
from sse_starlette.sse import EventSourceResponse

from app.api.files import stored_file

log = logging.getLogger(__name__)

router = APIRouter(prefix="/api", tags=["chat"])


class ChatRequest(BaseModel):
    file_id: str
    message: str = Field(default="", max_length=2000)
    requested_by: str = Field(default="", max_length=100)


class ResumeRequest(BaseModel):
    value: dict[str, Any]


def _config(thread_id: str) -> dict:
    return {"configurable": {"thread_id": thread_id}}


def _event(name: str, data: dict) -> dict:
    return {"event": name, "data": json.dumps(data)}


async def _pending_interrupt(graph, thread_id: str) -> Any | None:
    snapshot = await graph.aget_state(_config(thread_id))
    for task in snapshot.tasks:
        if task.interrupts:
            return task.interrupts[0].value
    return None


async def _stream(graph, graph_input: Any, thread_id: str) -> AsyncIterator[dict]:
    config = _config(thread_id)
    yield _event("thread", {"thread_id": thread_id})
    try:
        async for mode, chunk in graph.astream(graph_input, config, stream_mode=["updates", "custom"]):
            if mode == "custom" and isinstance(chunk, dict) and "step" in chunk:
                yield _event("step", {"label": chunk["step"]})
            elif mode == "updates" and "__interrupt__" in chunk:
                yield _event("interrupt", chunk["__interrupt__"][0].value)
        snapshot = await graph.aget_state(config)
        if not snapshot.next:
            v = snapshot.values
            yield _event("done", {"outcome": v.get("outcome"), "result": v.get("result"),
                                  "issue_key": v.get("issue_key"), "issue_url": v.get("issue_url")})
    except Exception:  # noqa: BLE001 - unexpected failure: log it, tell the user plainly
        log.exception("Agent run failed (thread %s)", thread_id)
        yield _event("error", {"message": "Something went wrong while processing the document. "
                                          "Check the backend log and try again."})


@router.post("/chat")
async def chat(body: ChatRequest, request: Request):
    path = stored_file(body.file_id)
    thread_id = uuid.uuid4().hex
    graph_input = {
        "file_id": body.file_id,
        "file_name": path.name,
        "file_path": str(path.resolve()),
        "user_message": body.message.strip(),
        "requested_by": body.requested_by.strip(),
    }
    return EventSourceResponse(_stream(request.app.state.graph, graph_input, thread_id))


@router.post("/threads/{thread_id}/resume")
async def resume(thread_id: str, body: ResumeRequest, request: Request):
    graph = request.app.state.graph
    if await _pending_interrupt(graph, thread_id) is None:
        raise HTTPException(409, "This conversation is not waiting for an answer.")
    return EventSourceResponse(_stream(graph, Command(resume=body.value), thread_id))


@router.get("/threads/{thread_id}")
async def get_thread(thread_id: str, request: Request) -> dict:
    graph = request.app.state.graph
    snapshot = await graph.aget_state(_config(thread_id))
    if not snapshot.values:
        raise HTTPException(404, "Unknown conversation")
    v = snapshot.values
    waiting = await _pending_interrupt(graph, thread_id)
    if isinstance(waiting, dict) and waiting.get("type") == "review":
        # The saved payload records Jira's status when the draft was made; report it as it is now.
        waiting = {**waiting, "jira_configured": request.app.state.jira.configured}
    return {
        "thread_id": thread_id,
        "file_name": v.get("file_name"),
        "status": "waiting" if waiting is not None else ("done" if not snapshot.next else "running"),
        "interrupt": waiting,
        "outcome": v.get("outcome"),
        "result": v.get("result"),
        "issue_key": v.get("issue_key"),
        "issue_url": v.get("issue_url"),
    }
