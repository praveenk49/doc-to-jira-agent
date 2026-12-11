"""Pause for the user. Nothing is written to Jira unless the user approves here."""

from langgraph.types import interrupt
from pydantic import ValidationError

from app.agent.deps import Deps
from app.agent.nodes.draft_ticket import clean_draft
from app.agent.schemas import DRAFT_SCHEMAS

ACTIONS = {"approve", "regenerate", "existing", "cancel"}


def make(deps: Deps):
    async def human_review(state: dict) -> dict:
        meta = state["metadata"]
        answer = interrupt({
            "type": "review",
            "kind": state["kind"],
            "issue_type": meta["issue_type"],
            "project_key": deps.settings.jira_project_key,
            # Live, not meta["jira"]: a draft made before Jira was connected must become creatable
            # once it is (the thread's saved state would otherwise say "not connected" forever).
            "jira_configured": deps.jira.configured,
            "draft": state["draft"],
            "duplicates": state.get("duplicates", []),
            "allowed": {"priorities": meta["priorities"], "components": meta["components"]},
            "condensed": state.get("condensed", False),
            "error": state.get("error"),
        }) or {}

        action = answer.get("action")
        if action not in ACTIONS:
            return {"error": f"Unknown action: {action!r}"}

        if action == "approve":
            try:
                edited = DRAFT_SCHEMAS[state["kind"]].model_validate(answer.get("draft") or state["draft"])
            except ValidationError as e:
                problems = "; ".join(f"{'.'.join(map(str, err['loc']))}: {err['msg']}" for err in e.errors())
                return {"error": f"The edited ticket is not valid: {problems}"}
            draft = clean_draft(edited.model_dump(), meta["priorities"], meta["components"])
            return {"decision": {"action": "approve"}, "draft": draft, "error": None}

        if action == "regenerate":
            return {"decision": {"action": "regenerate"}, "feedback": str(answer.get("feedback", "")).strip()
                    or "Make it more specific and complete.", "error": None}

        if action == "existing":
            key = str(answer.get("issue_key", "")).strip().upper()
            if key not in {d["key"] for d in state.get("duplicates", [])}:
                return {"error": f"{key or 'That issue'} is not one of the similar issues found."}
            return {"decision": {"action": "existing", "issue_key": key}, "error": None}

        return {"decision": {"action": "cancel"}, "outcome": "cancelled", "error": None}

    return human_review
