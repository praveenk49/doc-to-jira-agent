import uuid

import pytest
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.types import Command

from app.agent.deps import Deps
from app.agent.graph import build_graph
from tests.fakes import SETTINGS, FakeJira, FakeLlm


@pytest.fixture
def doc(tmp_path):
    path = tmp_path / "report.txt"
    path.write_text("When I click Login on Safari the login button does nothing.", encoding="utf-8")
    return path


def make(llm=None, jira=None):
    llm, jira = llm or FakeLlm(), jira or FakeJira()
    graph = build_graph(Deps(llm=llm, jira=jira, settings=SETTINGS), InMemorySaver())
    return graph, llm, jira, {"configurable": {"thread_id": str(uuid.uuid4())}}


def start(doc, note=""):
    return {"file_id": "f1", "file_name": doc.name, "file_path": str(doc),
            "user_message": note, "requested_by": "Gaurav"}


def pending(graph, config):
    return graph.get_state(config).tasks[0].interrupts[0].value


async def test_bug_flow_pauses_for_review_then_creates_and_attaches(doc):
    graph, llm, jira, config = make()
    await graph.ainvoke(start(doc), config)

    review = pending(graph, config)
    assert review["type"] == "review"
    assert review["issue_type"] == "Bug"
    assert jira.created == []  # nothing written before approval

    # draft was cleaned: valid priority casing, unknown component dropped, labels slugged
    assert review["draft"]["priority"] == "High"
    assert review["draft"]["components"] == ["Web"]
    assert review["draft"]["labels"] == ["login-page", "safari"]

    result = await graph.ainvoke(Command(resume={"action": "approve"}), config)

    assert result["outcome"] == "created"
    created = jira.created[0]
    assert created["issue_type"] == "Bug"
    assert "ai-generated" in created["labels"]
    assert "## Steps to reproduce\n1. Open /login" in created["description"]
    assert "Requested by: Gaurav | Source: report.txt" in created["description"]
    assert '- "the login button does nothing"' in created["description"]
    assert "> " not in created["description"]
    assert jira.attached == [("SAND-7", [str(doc)])]
    assert "SAND-7" in result["result"]


async def test_user_edits_are_used(doc):
    graph, _, jira, config = make()
    await graph.ainvoke(start(doc), config)
    draft = dict(pending(graph, config)["draft"], summary="Edited title")
    await graph.ainvoke(Command(resume={"action": "approve", "draft": draft}), config)
    assert jira.created[0]["summary"] == "Edited title"


async def test_invalid_edit_asks_again(doc):
    graph, _, jira, config = make(llm=FakeLlm(kind="feature"))
    await graph.ainvoke(start(doc), config)
    draft = dict(pending(graph, config)["draft"], acceptance_criteria=[])
    await graph.ainvoke(Command(resume={"action": "approve", "draft": draft}), config)

    again = pending(graph, config)
    assert "acceptance_criteria" in again["error"]
    assert jira.created == []


async def test_feature_uses_story_type(doc):
    graph, _, jira, config = make(llm=FakeLlm(kind="feature"))
    await graph.ainvoke(start(doc), config)
    assert pending(graph, config)["issue_type"] == "Story"
    await graph.ainvoke(Command(resume={"action": "approve"}), config)
    assert jira.created[0]["issue_type"] == "Story"
    assert "## Acceptance criteria" in jira.created[0]["description"]


async def test_unclear_asks_user_then_continues(doc):
    graph, _, _, config = make(llm=FakeLlm(kind="unclear"))
    await graph.ainvoke(start(doc), config)
    assert pending(graph, config)["type"] == "question"

    await graph.ainvoke(Command(resume={"kind": "feature"}), config)
    assert pending(graph, config)["issue_type"] == "Story"


async def test_regenerate_redrafts_with_feedback(doc):
    graph, llm, _, config = make()
    await graph.ainvoke(start(doc), config)
    await graph.ainvoke(Command(resume={"action": "regenerate", "feedback": "mention Safari only"}), config)

    assert pending(graph, config)["type"] == "review"
    last_prompt = llm.structured_calls[-1][1][-1].content
    assert "mention Safari only" in last_prompt


async def test_cancel_creates_nothing(doc):
    graph, _, jira, config = make()
    await graph.ainvoke(start(doc), config)
    result = await graph.ainvoke(Command(resume={"action": "cancel"}), config)
    assert result["outcome"] == "cancelled"
    assert jira.created == []


async def test_existing_issue_gets_a_comment(doc):
    dup = {"key": "SAND-3", "summary": "Login broken", "status": "Open", "url": "u"}
    graph, _, jira, config = make(jira=FakeJira(duplicates=[dup]))
    await graph.ainvoke(start(doc), config)
    assert pending(graph, config)["duplicates"] == [dup]

    result = await graph.ainvoke(Command(resume={"action": "existing", "issue_key": "SAND-3"}), config)
    assert result["outcome"] == "commented"
    assert jira.comments[0][0] == "SAND-3"
    assert jira.created == []


async def test_existing_issue_must_be_one_found(doc):
    graph, _, jira, config = make()
    await graph.ainvoke(start(doc), config)
    await graph.ainvoke(Command(resume={"action": "existing", "issue_key": "OTHER-1"}), config)
    assert "not one of the similar issues" in pending(graph, config)["error"]
    assert jira.comments == []


async def test_failed_create_returns_to_review(doc):
    graph, _, jira, config = make(jira=FakeJira(fail_create=True))
    await graph.ainvoke(start(doc), config)
    await graph.ainvoke(Command(resume={"action": "approve"}), config)

    review = pending(graph, config)
    assert "503" in review["error"]
    result = await graph.ainvoke(Command(resume={"action": "approve"}), config)
    assert result["outcome"] == "created"


async def test_without_jira_drafts_but_cannot_create(doc):
    graph, _, _, config = make(jira=FakeJira(configured=False))
    await graph.ainvoke(start(doc), config)
    review = pending(graph, config)
    assert review["jira_configured"] is False
    assert review["draft"]["priority"] is None  # no allowed list → no priority


async def test_draft_made_before_jira_connected_can_be_created_after(doc):
    jira = FakeJira(configured=False)
    graph, _, _, config = make(jira=jira)
    await graph.ainvoke(start(doc), config)
    assert pending(graph, config)["jira_configured"] is False

    jira._configured = True  # backend restarted with Jira settings
    await graph.ainvoke(Command(resume={"action": "regenerate", "feedback": "x"}), config)
    assert pending(graph, config)["jira_configured"] is True

    result = await graph.ainvoke(Command(resume={"action": "approve"}), config)
    assert result["outcome"] == "created"


async def test_unsupported_file_stops_with_message(tmp_path):
    bad = tmp_path / "photo.png"
    bad.write_bytes(b"\x89PNG")
    graph, _, _, config = make()
    result = await graph.ainvoke(start(bad), config)
    assert result["outcome"] == "failed"
    assert "not supported" in result["result"]


async def test_long_document_is_condensed_before_drafting(tmp_path):
    long_doc = tmp_path / "long.txt"
    long_doc.write_text(("The export page times out after 30 seconds. " * 40 + "\n\n") * 20, encoding="utf-8")
    graph, llm, _, config = make()
    await graph.ainvoke(start(long_doc), config)
    assert llm.text_calls >= 2
    draft_prompt = llm.structured_calls[-1][1][-1].content
    assert "condensed fact" in draft_prompt
    assert "times out after 30 seconds" not in draft_prompt
