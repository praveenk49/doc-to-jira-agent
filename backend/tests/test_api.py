import json

import pytest
from fastapi.testclient import TestClient
from langgraph.checkpoint.memory import InMemorySaver

from app.agent.deps import Deps
from app.agent.graph import build_graph
from app.api import chat, files
from app.config import get_settings
from tests.fakes import SETTINGS, FakeJira, FakeLlm


@pytest.fixture
def client(tmp_path, monkeypatch):
    from fastapi import FastAPI

    settings = SETTINGS.model_copy(update={"data_dir": tmp_path})
    monkeypatch.setattr(files, "get_settings", lambda: settings)
    get_settings.cache_clear()

    app = FastAPI()
    app.include_router(files.router)
    app.include_router(chat.router)
    jira = FakeJira()
    app.state.graph = build_graph(Deps(llm=FakeLlm(), jira=jira, settings=settings), InMemorySaver())
    app.state.jira = jira
    return TestClient(app)


def events(response) -> list[tuple[str, dict]]:
    out, name = [], None
    for line in response.text.replace("\r\n", "\n").split("\n"):
        if line.startswith("event:"):
            name = line[6:].strip()
        elif line.startswith("data:") and name:
            out.append((name, json.loads(line[5:].strip())))
    return out


def upload(client, name="bug.txt", data=b"Login button does nothing on Safari"):
    return client.post("/api/files", files={"file": (name, data, "text/plain")})


def test_upload_rejects_unsupported_type(client):
    assert upload(client, "x.exe").status_code == 415


def test_full_flow_over_http(client):
    file_id = upload(client).json()["file_id"]

    first = events(client.post("/api/chat", json={"file_id": file_id, "requested_by": "Gaurav"}))
    names = [n for n, _ in first]
    assert names[0] == "thread" and "step" in names and names[-1] == "interrupt"
    thread_id = first[0][1]["thread_id"]
    assert first[-1][1]["type"] == "review"

    state = client.get(f"/api/threads/{thread_id}").json()
    assert state["status"] == "waiting" and state["interrupt"]["type"] == "review"

    second = events(client.post(f"/api/threads/{thread_id}/resume", json={"value": {"action": "approve"}}))
    done = dict(second)["done"]
    assert done["outcome"] == "created" and done["issue_key"] == "SAND-7"

    assert client.post(f"/api/threads/{thread_id}/resume", json={"value": {"action": "approve"}}).status_code == 409


def test_chat_with_unknown_file_is_404(client):
    assert client.post("/api/chat", json={"file_id": "0" * 32}).status_code == 404
