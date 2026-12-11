from langgraph.types import interrupt

from app.agent.deps import Deps


def make(deps: Deps):
    async def ask_user(state: dict) -> dict:
        answer = interrupt({
            "type": "question",
            "question": "I couldn't tell from the document. Is it reporting a bug, or asking for a new feature?",
            "reason": state.get("kind_reason", ""),
            "options": [
                {"value": "bug", "label": f"Bug ({deps.settings.jira_bug_type})"},
                {"value": "feature", "label": f"New feature ({deps.settings.jira_feature_type})"},
            ],
        })
        kind = (answer or {}).get("kind")
        if kind not in ("bug", "feature"):
            return {"outcome": "cancelled"}
        return {"kind": kind, "kind_reason": "Chosen by the user."}

    return ask_user
