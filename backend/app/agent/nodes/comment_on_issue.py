from app.agent.deps import Deps
from app.agent.nodes._common import emit, guarded
from app.agent.render import render_comment


def make(deps: Deps):
    @guarded
    async def comment_on_issue(state: dict) -> dict:
        key = state["decision"]["issue_key"]
        emit(f"Adding the report as a comment on {key}")
        await deps.jira.comment(
            key, render_comment(state["kind"], state["draft"], state.get("requested_by", ""), state["file_name"])
        )
        return {"issue_key": key, "issue_url": deps.jira.browse_url(key), "outcome": "commented", "error": None}

    return comment_on_issue
