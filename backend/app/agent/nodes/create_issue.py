from app.agent.deps import Deps
from app.agent.nodes._common import emit, guarded
from app.agent.render import render_description

AGENT_LABEL = "ai-generated"


def make(deps: Deps):
    @guarded
    async def create_issue(state: dict) -> dict:
        draft = state["draft"]
        issue_type = state["metadata"]["issue_type"]
        emit(f"Creating the {issue_type} in Jira")
        key = await deps.jira.create_issue(
            issue_type=issue_type,
            summary=draft["summary"],
            description=render_description(state["kind"], draft, state.get("requested_by", ""), state["file_name"]),
            labels=list(dict.fromkeys([*draft.get("labels", []), AGENT_LABEL])),
            priority=draft.get("priority"),
            components=draft.get("components", []),
        )
        return {"issue_key": key, "issue_url": deps.jira.browse_url(key), "outcome": "created", "error": None}

    return create_issue
