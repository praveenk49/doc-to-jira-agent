from app.agent.deps import Deps
from app.agent.nodes._common import emit, guarded


def make(deps: Deps):
    @guarded
    async def load_jira_metadata(state: dict) -> dict:
        s = deps.settings
        issue_type = s.jira_bug_type if state["kind"] == "bug" else s.jira_feature_type
        if not deps.jira.configured:
            return {"metadata": {"issue_type": issue_type, "priorities": [], "components": [], "jira": False}}
        emit(f"Loading {issue_type} fields from Jira project {s.jira_project_key}")
        meta = await deps.jira.project_metadata(issue_type)
        return {"metadata": {**meta, "jira": True}}

    return load_jira_metadata
