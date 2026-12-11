"""Phase 0 connection check.

    python scripts/check_setup.py            # read-only: Groq ping, MCP tools, Jira project access
    python scripts/check_setup.py --create   # also creates ONE test Story in JIRA_PROJECT_KEY
                                             # and attaches a small text file to it

Run --create only against the sandbox project. The Story is labelled `ai-agent-test`
so it is easy to find and delete afterwards.
"""

import argparse
import asyncio
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.config import get_settings  # noqa: E402
from app.jira.gateway import JiraError, JiraGateway  # noqa: E402
from app.mcp.client import get_jira_tools, tool_result_text  # noqa: E402

TEST_DESCRIPTION = """## Background
This Story was created by the **doc-to-jira-agent** Phase 0 check.

## Acceptance criteria
- Headings render as headings
- This list renders as a bulleted list
- `inline code` renders as code

Requested by: setup check · Created by AI Ticket Bot
"""


def ok(msg: str) -> None:
    print(f"  [ok]   {msg}")


def fail(msg: str) -> None:
    print(f"  [FAIL] {msg}")


def check_config() -> bool:
    print("1. Configuration (.env)")
    s = get_settings()
    missing = [
        name
        for name, value in {
            "GROQ_API_KEYS": ",".join(s.groq_keys),
            "JIRA_URL": s.jira_url,
            "JIRA_USERNAME": s.jira_username,
            "JIRA_API_TOKEN": s.jira_api_token.get_secret_value(),
            "JIRA_PROJECT_KEY": s.jira_project_key,
        }.items()
        if not value
    ]
    if missing:
        fail(f"missing: {', '.join(missing)}")
        return False
    if not s.jira_url.rstrip("/").endswith(".atlassian.net"):
        fail(f"JIRA_URL should be a Jira Cloud site (*.atlassian.net), got {s.jira_url}")
        return False
    ok(f"project {s.jira_project_key} on {s.jira_url}, model {s.groq_model}")
    return True


def check_groq() -> bool:
    print("2. Groq")
    from langchain_core.messages import HumanMessage

    from app.llm.groq import get_llm_pool

    pool = get_llm_pool()
    try:
        reply = asyncio.run(pool.text([HumanMessage("Reply with the single word: pong")]))
        ok(f"model replied: {reply.strip()[:40]!r} ({pool.status()})")
        return True
    except Exception as e:  # noqa: BLE001 - report any provider error plainly
        fail(f"{type(e).__name__}: {e}")
        return False


def describe(tool) -> str:
    schema = tool.args_schema if isinstance(tool.args_schema, dict) else tool.args_schema.model_json_schema()
    return ", ".join(schema.get("properties", {}).keys())


async def check_jira(create: bool) -> bool:
    print("3. Jira MCP server")
    s = get_settings()
    try:
        tools = await get_jira_tools()
    except Exception as e:  # noqa: BLE001
        fail(f"could not start mcp-atlassian: {type(e).__name__}: {e}")
        return False
    ok(f"{len(tools)} tools: {', '.join(sorted(tools))}")

    for needed in ("jira_search", "jira_create_issue", "jira_add_comment", "jira_update_issue"):
        if needed not in tools:
            fail(f"tool {needed} not offered by this mcp-atlassian version")
            return False
        print(f"         {needed}({describe(tools[needed])})")

    search = await tools["jira_search"].ainvoke(
        {"jql": f"project = {s.jira_project_key} ORDER BY created DESC", "limit": 1}
    )
    text = tool_result_text(search)
    if "error" in text.lower()[:200]:
        fail(f"search in {s.jira_project_key} failed: {text[:300]}")
        return False
    ok(f"bot can search project {s.jira_project_key}")

    if not create:
        print("   (skipping create; rerun with --create to make one test Story)")
        return True

    created = await tools["jira_create_issue"].ainvoke(
        {
            "project_key": s.jira_project_key,
            "summary": "[TEST] doc-to-jira-agent setup check",
            "issue_type": s.jira_feature_type,
            "description": TEST_DESCRIPTION,
            "additional_fields": json.dumps({"labels": ["ai-agent-test"]}),
        }
    )
    created_text = tool_result_text(created)
    try:
        payload = json.loads(created_text)
        issue = payload.get("issue", payload)
        key = issue["key"]
    except (ValueError, KeyError, TypeError):
        fail(f"create returned something unexpected: {created_text[:400]}")
        return False
    ok(f"created {key}: {s.jira_url.rstrip('/')}/browse/{key}")

    # Same place and same success rule as real uploads (mcp-atlassian only reads files inside
    # its working directory, the data folder).
    folder = s.upload_dir / "setup-check"
    folder.mkdir(parents=True, exist_ok=True)
    attachment = folder / "setup-check.txt"
    attachment.write_text("Attachment uploaded by the doc-to-jira-agent setup check.\n", encoding="utf-8")
    try:
        await JiraGateway(tools, s).attach(key, [str(attachment.resolve())])
        ok("attachment uploaded")
    except JiraError as e:
        fail(str(e))
        return False
    print("   Open the issue and check the description renders headings, a bullet list and code.")
    return True


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--create", action="store_true", help="create one test Story in the sandbox project")
    args = parser.parse_args()

    if not check_config():
        sys.exit(1)
    groq_ok = check_groq()
    jira_ok = asyncio.run(check_jira(args.create))
    print()
    print("All checks passed." if groq_ok and jira_ok else "Some checks failed (see above).")
    sys.exit(0 if groq_ok and jira_ok else 1)


if __name__ == "__main__":
    main()
