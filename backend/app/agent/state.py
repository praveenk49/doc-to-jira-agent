from typing import Any, TypedDict


class TicketState(TypedDict, total=False):
    # Input
    file_id: str
    file_name: str
    file_path: str
    user_message: str
    requested_by: str

    # Document
    doc_text: str          # condensed if the original was over budget
    condensed: bool

    # Classification
    kind: str              # "bug" | "feature" | "unclear"
    kind_reason: str

    # Jira project metadata for the chosen kind
    metadata: dict[str, Any]   # issue_type, priorities, components, jira (bool)

    # Draft + review
    draft: dict[str, Any]
    feedback: str              # reviewer's note when asking for a regenerate
    duplicates: list[dict[str, Any]]
    decision: dict[str, Any]

    # Outcome
    issue_key: str
    issue_url: str
    outcome: str               # created | commented | cancelled | failed
    attach_note: str
    result: str                # final chat message (Markdown)
    error: str | None
