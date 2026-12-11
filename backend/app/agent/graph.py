"""The ticket agent.

parse_document → condense → classify ─┬─ unclear → ask_user ─┐
                                      └─ bug / feature ───────┴→ load_jira_metadata → draft_ticket
→ check_duplicates → human_review ─┬─ approve    → create_issue → attach_document → respond
                                   ├─ existing   → comment_on_issue → respond
                                   ├─ regenerate → draft_ticket
                                   └─ cancel     → respond
Any expected failure sets `error` and goes to `respond`, except a failed create, which returns to
human_review so the user can retry or cancel.
"""

from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.graph import END, START, StateGraph

from app.agent.deps import Deps
from app.agent.nodes import (
    ask_user,
    attach_document,
    check_duplicates,
    classify,
    comment_on_issue,
    condense,
    create_issue,
    draft_ticket,
    human_review,
    load_jira_metadata,
    parse_document,
    respond,
)
from app.agent.state import TicketState


def _next_or_respond(next_node: str):
    def route(state: dict) -> str:
        return "respond" if state.get("error") else next_node

    return route


def _after_classify(state: dict) -> str:
    if state.get("error"):
        return "respond"
    return "ask_user" if state.get("kind") == "unclear" else "load_jira_metadata"


def _after_ask_user(state: dict) -> str:
    return "respond" if state.get("outcome") == "cancelled" else "load_jira_metadata"


def _after_review(state: dict) -> str:
    if state.get("error"):
        return "human_review"  # invalid edit or unknown action: ask again
    return {
        "approve": "create_issue",
        "existing": "comment_on_issue",
        "regenerate": "draft_ticket",
        "cancel": "respond",
    }[state["decision"]["action"]]


def _after_create(state: dict) -> str:
    return "human_review" if state.get("error") else "attach_document"


def build_graph(deps: Deps, checkpointer: BaseCheckpointSaver | None = None):
    g = StateGraph(TicketState)
    for module in (parse_document, condense, classify, ask_user, load_jira_metadata, draft_ticket,
                   check_duplicates, human_review, create_issue, attach_document, comment_on_issue, respond):
        name = module.__name__.rsplit(".", 1)[-1]
        g.add_node(name, module.make(deps))

    g.add_edge(START, "parse_document")
    g.add_conditional_edges("parse_document", _next_or_respond("condense"), ["condense", "respond"])
    g.add_conditional_edges("condense", _next_or_respond("classify"), ["classify", "respond"])
    g.add_conditional_edges("classify", _after_classify, ["ask_user", "load_jira_metadata", "respond"])
    g.add_conditional_edges("ask_user", _after_ask_user, ["load_jira_metadata", "respond"])
    g.add_conditional_edges("load_jira_metadata", _next_or_respond("draft_ticket"), ["draft_ticket", "respond"])
    g.add_conditional_edges("draft_ticket", _next_or_respond("check_duplicates"), ["check_duplicates", "respond"])
    g.add_edge("check_duplicates", "human_review")
    g.add_conditional_edges("human_review", _after_review,
                            ["create_issue", "comment_on_issue", "draft_ticket", "respond", "human_review"])
    g.add_conditional_edges("create_issue", _after_create, ["attach_document", "human_review"])
    g.add_edge("attach_document", "respond")
    g.add_conditional_edges("comment_on_issue", _next_or_respond("respond"), ["respond"])
    g.add_edge("respond", END)
    return g.compile(checkpointer=checkpointer)
