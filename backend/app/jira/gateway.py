"""The agent's only door to Jira: a thin wrapper over the mcp-atlassian MCP tools.

One MCP session (one mcp-atlassian subprocess) is opened at app start and shared. Tool output is
JSON text whose exact shape varies between mcp-atlassian versions, so parsing here is defensive.
"""

from __future__ import annotations

import json
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

from langchain_core.tools import BaseTool

from app.config import Settings, get_settings
from app.mcp.client import build_client, tool_result_text

log = logging.getLogger(__name__)

USED_TOOLS = {
    "jira_get_project_issue_types",
    "jira_get_create_fields",
    "jira_get_project_components",
    "jira_search",
    "jira_create_issue",
    "jira_update_issue",
    "jira_add_comment",
}


class JiraError(Exception):
    pass


class JiraNotConfigured(JiraError):
    def __init__(self) -> None:
        super().__init__(
            "Jira is not configured yet (JIRA_URL, JIRA_USERNAME, JIRA_API_TOKEN, JIRA_PROJECT_KEY in .env)."
        )


def _parse(text: str) -> Any:
    try:
        return json.loads(text)
    except ValueError:
        return text


def _find_list(data: Any, *keys: str) -> list:
    if isinstance(data, list):
        return data
    if isinstance(data, dict):
        for key in keys:
            if isinstance(data.get(key), list):
                return data[key]
    return []


def _name(item: Any) -> str | None:
    if isinstance(item, str):
        return item
    if isinstance(item, dict):
        return item.get("name") or item.get("value")
    return None


class JiraGateway:
    def __init__(self, tools: dict[str, BaseTool] | None, settings: Settings | None = None) -> None:
        self._tools = tools
        self.settings = settings or get_settings()

    @property
    def configured(self) -> bool:
        return self._tools is not None

    @property
    def project_key(self) -> str:
        return self.settings.jira_project_key

    def browse_url(self, key: str) -> str:
        return f"{self.settings.jira_url.rstrip('/')}/browse/{key}"

    async def _call(self, name: str, args: dict) -> Any:
        if self._tools is None:
            raise JiraNotConfigured()
        tool = self._tools.get(name)
        if tool is None:
            raise JiraError(f"The Jira MCP server does not offer {name}.")
        try:
            result = await tool.ainvoke(args)
        except Exception as e:  # noqa: BLE001 - MCP tool errors arrive as ToolException
            raise JiraError(f"Jira call {name} failed: {e}") from e
        return _parse(tool_result_text(result))

    async def project_metadata(self, issue_type_name: str) -> dict:
        """Issue type id, allowed priorities and components for creating `issue_type_name`."""
        types = _find_list(await self._call("jira_get_project_issue_types", {"project_key": self.project_key}),
                           "issue_types", "issueTypes", "values")
        match = next((t for t in types if isinstance(t, dict)
                      and str(t.get("name", "")).lower() == issue_type_name.lower()), None)
        if match is None:
            names = ", ".join(sorted(n for n in (_name(t) for t in types) if n))
            raise JiraError(f'Project {self.project_key} has no issue type "{issue_type_name}". It has: {names}.')

        priorities: list[str] = []
        try:
            fields = _find_list(
                await self._call("jira_get_create_fields",
                                 {"project_key": self.project_key, "issue_type_id": str(match.get("id"))}),
                "fields", "values")
            for field in fields:
                if isinstance(field, dict) and "priority" in (field.get("fieldId"), field.get("id"), field.get("key")):
                    priorities = [n for n in (_name(v) for v in field.get("allowedValues") or []) if n]
        except JiraError as e:
            log.warning("Could not read create fields: %s", e)

        components: list[str] = []
        try:
            raw = await self._call("jira_get_project_components", {"project_key": self.project_key})
            components = [n for n in (_name(c) for c in _find_list(raw, "components", "values")) if n]
        except JiraError as e:
            log.warning("Could not read components: %s", e)

        return {"issue_type": match.get("name"), "priorities": priorities, "components": components}

    async def search(self, jql: str, limit: int = 5) -> list[dict]:
        data = await self._call("jira_search", {"jql": jql, "limit": limit, "fields": "summary,status"})
        found = []
        for issue in _find_list(data, "issues"):
            if not isinstance(issue, dict) or not issue.get("key"):
                continue
            fields = issue.get("fields") if isinstance(issue.get("fields"), dict) else issue
            status = fields.get("status")
            found.append({
                "key": issue["key"],
                "summary": fields.get("summary", ""),
                "status": _name(status) or "",
                "url": self.browse_url(issue["key"]),
            })
        return found

    async def create_issue(self, *, issue_type: str, summary: str, description: str,
                           labels: list[str], priority: str | None, components: list[str]) -> str:
        extra: dict[str, Any] = {"labels": labels}
        if priority:
            extra["priority"] = {"name": priority}
        args = {
            "project_key": self.project_key,
            "summary": summary,
            "issue_type": issue_type,
            "description": description,
            "additional_fields": json.dumps(extra),
        }
        if components:
            args["components"] = ",".join(components)
        data = await self._call("jira_create_issue", args)
        issue = data.get("issue", data) if isinstance(data, dict) else {}
        key = issue.get("key") if isinstance(issue, dict) else None
        if not key:
            raise JiraError(f"Jira did not return an issue key: {str(data)[:300]}")
        return key

    async def attach(self, key: str, paths: list[str]) -> None:
        """Upload files. mcp-atlassian reports `success: true` even when every file failed, so
        success means: nothing in `failed` and every file present in `uploaded`."""
        data = await self._call("jira_update_issue", {
            "issue_key": key, "fields": "{}", "attachments": json.dumps(paths), "return_fields": "attachment",
        })
        issue = data.get("issue", {}) if isinstance(data, dict) else {}
        results = issue.get("attachment_results") if isinstance(issue, dict) else None
        if not isinstance(results, dict):
            raise JiraError(f"Jira did not report the attachment result: {str(data)[:300]}")
        failed = results.get("failed") or []
        uploaded = results.get("uploaded") or []
        if failed or len(uploaded) < len(paths):
            reasons = "; ".join(str(f.get("error", f)) if isinstance(f, dict) else str(f) for f in failed)
            raise JiraError(f"Attachment upload failed{': ' + reasons if reasons else ''}")

    async def comment(self, key: str, body: str) -> None:
        await self._call("jira_add_comment", {"issue_key": key, "body": body})


def jira_configured(s: Settings) -> bool:
    return bool(s.jira_url and s.jira_username and s.jira_api_token.get_secret_value() and s.jira_project_key)


@asynccontextmanager
async def open_jira_gateway() -> AsyncIterator[JiraGateway]:
    """One mcp-atlassian session for the app's lifetime. Yields an unconfigured gateway when the
    Jira settings are missing, so drafting still works without Jira."""
    s = get_settings()
    if not jira_configured(s):
        log.warning("Jira is not configured; tickets can be drafted but not created.")
        yield JiraGateway(None, s)
        return

    from langchain_mcp_adapters.tools import load_mcp_tools

    async with build_client().session("jira") as session:
        tools = {t.name: t for t in await load_mcp_tools(session) if t.name in USED_TOOLS}
        missing = USED_TOOLS - tools.keys()
        if missing:
            log.error("Jira MCP server is missing tools %s; check the Jira settings in .env", sorted(missing))
        yield JiraGateway(tools, s)
