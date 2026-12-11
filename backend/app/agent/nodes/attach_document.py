from app.agent.deps import Deps
from app.agent.nodes._common import emit, log
from app.jira.gateway import JiraError


def make(deps: Deps):
    async def attach_document(state: dict) -> dict:
        emit(f"Attaching {state['file_name']} to {state['issue_key']}")
        try:
            await deps.jira.attach(state["issue_key"], [state["file_path"]])
            return {"attach_note": ""}
        except JiraError as e:  # the issue exists; a failed attachment is reported, not fatal
            log.warning("Attachment failed: %s", e)
            return {"attach_note": f"The issue was created, but attaching {state['file_name']} failed: {e}"}

    return attach_document
