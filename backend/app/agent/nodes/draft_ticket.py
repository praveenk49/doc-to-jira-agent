import re
from typing import Any

from app.agent.deps import Deps
from app.agent.nodes._common import emit, guarded
from app.agent.prompts import draft_messages
from app.agent.schemas import DRAFT_SCHEMAS, SUMMARY_MAX


def clean_draft(draft: dict[str, Any], priorities: list[str], components: list[str]) -> dict[str, Any]:
    """Enforce what the LLM was told: valid priority/components only, short summary, tidy labels."""
    out = dict(draft)
    summary = " ".join(str(out.get("summary", "")).split())
    out["summary"] = summary if len(summary) <= SUMMARY_MAX else summary[: SUMMARY_MAX - 1].rstrip() + "…"

    by_lower = {p.lower(): p for p in priorities}
    out["priority"] = by_lower.get(str(out.get("priority") or "").lower())

    allowed = {c.lower(): c for c in components}
    out["components"] = list(dict.fromkeys(allowed[c.lower()] for c in out.get("components", []) if c.lower() in allowed))

    labels = []
    for label in out.get("labels", []):
        label = re.sub(r"[^a-z0-9_-]+", "-", str(label).lower()).strip("-")
        if label and label not in labels:
            labels.append(label)
    out["labels"] = labels[:5]
    out["source_quotes"] = [q for q in out.get("source_quotes", []) if q][:3]
    return out


def make(deps: Deps):
    @guarded
    async def draft_ticket(state: dict) -> dict:
        kind = state["kind"]
        meta = state["metadata"]
        emit(f"Drafting the {meta['issue_type']}" + (" again with your feedback" if state.get("feedback") else ""))
        schema = DRAFT_SCHEMAS[kind]
        draft = await deps.llm.structured(
            schema,
            draft_messages(kind, state.get("user_message", ""), state["file_name"], state["doc_text"],
                           meta["priorities"], meta["components"], state.get("feedback", ""), state.get("draft")),
        )
        return {"draft": clean_draft(draft.model_dump(), meta["priorities"], meta["components"]),
                "feedback": "", "error": None}

    return draft_ticket
