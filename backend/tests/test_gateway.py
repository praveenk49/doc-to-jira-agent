"""JiraGateway parsing, using response shapes captured from a real Jira Cloud site."""

import json

import pytest

from app.jira.gateway import JiraError, JiraGateway
from tests.fakes import SETTINGS


class FakeTool:
    def __init__(self, response):
        self.response = response
        self.args = None

    async def ainvoke(self, args):
        self.args = args
        return json.dumps(self.response)


def gateway(**responses):
    return JiraGateway({name: FakeTool(r) for name, r in responses.items()}, SETTINGS)


def update_result(uploaded, failed):
    return {"message": "Issue updated successfully",
            "issue": {"key": "SAND-1", "attachment_results": {
                "success": True, "issue_key": "SAND-1", "total": 1, "uploaded": uploaded, "failed": failed}}}


async def test_attach_succeeds_when_file_uploaded():
    gw = gateway(jira_update_issue=update_result([{"filename": "a.txt"}], []))
    await gw.attach("SAND-1", ["C:/data/a.txt"])


async def test_attach_fails_although_jira_says_success():
    failed = [{"filename": "a.txt", "error": "Path traversal detected"}]
    gw = gateway(jira_update_issue=update_result([], failed))
    with pytest.raises(JiraError, match="Path traversal"):
        await gw.attach("SAND-1", ["C:/elsewhere/a.txt"])


async def test_metadata_reads_real_issue_type_list():
    gw = gateway(
        jira_get_project_issue_types=[{"id": "10004", "name": "Story"}, {"id": "10005", "name": "Bug"}],
        jira_get_create_fields=[{"field_id": "priority", "name": "Priority", "schema": {"type": "priority"}}],
        jira_get_project_components=[],
    )
    meta = await gw.project_metadata("bug")
    assert meta == {"issue_type": "Bug", "priorities": [], "components": []}


async def test_metadata_reports_missing_issue_type():
    gw = gateway(jira_get_project_issue_types=[{"id": "1", "name": "Task"}])
    with pytest.raises(JiraError, match='no issue type "Bug". It has: Task'):
        await gw.project_metadata("Bug")


async def test_search_parses_real_shape():
    gw = gateway(jira_search={"total": -1, "issues": [
        {"id": "1", "key": "SAND-4", "summary": "Subtask 2.1", "status": {"name": "To Do"}}]})
    assert await gw.search("project = SAND") == [
        {"key": "SAND-4", "summary": "Subtask 2.1", "status": "To Do",
         "url": "https://acme.atlassian.net/browse/SAND-4"}]
