"""Draft → Jira description (Markdown; mcp-atlassian converts it to ADF for Jira Cloud)."""

from typing import Any


def _section(title: str, body: str) -> list[str]:
    return [f"## {title}", body.strip(), ""] if body and body.strip() else []


def _bullets(items: list[str], numbered: bool = False) -> str:
    items = [i.strip() for i in items if i and i.strip()]
    return "\n".join(f"{n}. {i}" if numbered else f"- {i}" for n, i in enumerate(items, 1))


def _quotes(quotes: list[str]) -> str:
    # Bullets, not "> " blockquotes: mcp-atlassian turns consecutive blockquotes into stray
    # {quote} markers in Jira Cloud.
    return "\n".join(f'- "{q.strip()}"' for q in quotes if q and q.strip())


def footer(requested_by: str, file_name: str) -> str:
    who = requested_by.strip() or "unknown"
    return f"_Requested by: {who} | Source: {file_name} | Created by AI Ticket Bot_"


def render_body(kind: str, draft: dict[str, Any]) -> str:
    out: list[str] = []
    if kind == "bug":
        out += _section("Environment", draft.get("environment", ""))
        out += _section("Steps to reproduce", _bullets(draft.get("steps_to_reproduce", []), numbered=True))
        out += _section("Expected result", draft.get("expected_result", ""))
        out += _section("Actual result", draft.get("actual_result", ""))
    else:
        out += _section("Background", draft.get("background", ""))
        out += _section("User story", draft.get("user_story", ""))
        out += _section("Requirements", _bullets(draft.get("requirements", [])))
        out += _section("Acceptance criteria", _bullets(draft.get("acceptance_criteria", [])))
        out += _section("Out of scope", _bullets(draft.get("out_of_scope", [])))
    out += _section("From the document", _quotes(draft.get("source_quotes", [])))
    return "\n".join(out).strip()


def render_description(kind: str, draft: dict[str, Any], requested_by: str, file_name: str) -> str:
    return f"{render_body(kind, draft)}\n\n---\n{footer(requested_by, file_name)}"


def render_comment(kind: str, draft: dict[str, Any], requested_by: str, file_name: str) -> str:
    return (
        f"**Related report: {draft.get('summary', '')}**\n\n{render_body(kind, draft)}\n\n---\n"
        f"{footer(requested_by, file_name)}"
    )
