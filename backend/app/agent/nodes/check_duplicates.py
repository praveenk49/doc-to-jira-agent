import re

from app.agent.deps import Deps
from app.agent.nodes._common import emit, log
from app.jira.gateway import JiraError

STOPWORDS = {
    "the", "and", "for", "with", "when", "from", "that", "this", "into", "not", "are", "was", "can",
    "cannot", "does", "should", "add", "new", "allow", "after", "before", "page", "user", "users",
}


def keywords(summary: str, limit: int = 6) -> list[str]:
    words = [w.lower() for w in re.findall(r"[A-Za-z0-9]{3,}", summary)]
    return list(dict.fromkeys(w for w in words if w not in STOPWORDS))[:limit]


def make(deps: Deps):
    async def check_duplicates(state: dict) -> dict:
        if not deps.jira.configured:
            return {"duplicates": []}
        words = keywords(state["draft"].get("summary", ""))
        if not words:
            return {"duplicates": []}
        emit("Looking for similar issues in Jira")
        jql = (
            f'project = "{deps.jira.project_key}" AND issuetype = "{state["metadata"]["issue_type"]}" '
            f'AND text ~ "{" ".join(words)}" ORDER BY updated DESC'
        )
        try:
            return {"duplicates": await deps.jira.search(jql, limit=5)}
        except JiraError as e:  # a failed duplicate search must not block ticket creation
            log.warning("Duplicate search failed: %s", e)
            return {"duplicates": []}

    return check_duplicates
