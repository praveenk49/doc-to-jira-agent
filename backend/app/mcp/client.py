"""MCP client for the Jira MCP server (mcp-atlassian).

The server runs as a stdio subprocess from this virtualenv. Only that process receives
the Jira credentials; the agent talks to Jira exclusively through its tools.
"""

import json
import shutil
import sys
from pathlib import Path
from typing import Any

from langchain_core.tools import BaseTool
from langchain_mcp_adapters.client import MultiServerMCPClient

from app.config import get_settings


def _mcp_atlassian_command() -> str:
    scripts = Path(sys.executable).parent
    for name in ("mcp-atlassian.exe", "mcp-atlassian"):
        candidate = scripts / name
        if candidate.exists():
            return str(candidate)
    found = shutil.which("mcp-atlassian")
    if found:
        return found
    raise RuntimeError("mcp-atlassian is not installed in this environment (pip install -e .)")


# mcp-atlassian calls load_dotenv(override=True) on start, which walks up from its install folder,
# finds this repo's .env and overrides what we pass (and would hand it the Groq keys). Pointing
# --env-file at an empty file stops that, so the subprocess sees only the variables below plus the
# MCP SDK's safe defaults (PATH, SYSTEMROOT, ...).
EMPTY_ENV_FILE = Path(__file__).with_name("empty.env")


def build_client() -> MultiServerMCPClient:
    """mcp-atlassian only uploads attachments that sit inside its working directory, so the
    subprocess runs in the data folder that holds the uploads."""
    s = get_settings()
    s.data_dir.mkdir(parents=True, exist_ok=True)
    env = {
        "JIRA_URL": s.jira_url,
        "JIRA_USERNAME": s.jira_username,
        "JIRA_API_TOKEN": s.jira_api_token.get_secret_value(),
        "TOOLSETS": "all",
    }
    return MultiServerMCPClient(
        {
            "jira": {
                "command": _mcp_atlassian_command(),
                "args": ["--env-file", str(EMPTY_ENV_FILE)],
                "transport": "stdio",
                "env": env,
                "cwd": str(s.data_dir),
            }
        }
    )


async def get_jira_tools() -> dict[str, BaseTool]:
    tools = await build_client().get_tools()
    return {t.name: t for t in tools}


def tool_result_text(result: Any) -> str:
    """Normalise an MCP tool result (string, content blocks, or tuple) to text."""
    if isinstance(result, tuple):
        result = result[0]
    if isinstance(result, str):
        return result
    if isinstance(result, list):
        parts = []
        for block in result:
            if isinstance(block, dict) and "text" in block:
                parts.append(block["text"])
            elif hasattr(block, "text"):
                parts.append(block.text)
            else:
                parts.append(str(block))
        return "\n".join(parts)
    return json.dumps(result, default=str)
