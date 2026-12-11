"""Structured outputs the LLM must fill. Kept here so prompts, nodes and the frontend
review card all agree on one shape."""

from typing import Literal

from pydantic import BaseModel, Field

SUMMARY_MAX = 120


class Classification(BaseModel):
    kind: Literal["bug", "feature", "unclear"] = Field(
        description="bug = something existing is broken; feature = something new or changed is requested; "
        "unclear = the document does not say which."
    )
    reason: str = Field(description="One sentence: why this kind, citing the document.")


class BugDraft(BaseModel):
    summary: str = Field(description=f"Short Jira title, at most {SUMMARY_MAX} characters.")
    environment: str = Field(default="", description="App, version, browser/OS if stated; empty if not stated.")
    steps_to_reproduce: list[str] = Field(default=[], description="Numbered steps as stated; empty if not stated.")
    expected_result: str = Field(default="", description="What should happen; empty if not stated.")
    actual_result: str = Field(description="What actually happens (the defect), including any error message verbatim.")
    priority: str | None = Field(default=None, description="One of the allowed priorities, or null.")
    labels: list[str] = Field(default=[], description="Lowercase, no spaces.")
    components: list[str] = Field(default=[], description="Only from the allowed components.")
    source_quotes: list[str] = Field(default=[], description="Up to 3 short exact quotes from the document.")


class FeatureDraft(BaseModel):
    summary: str = Field(description=f"Short Jira title, at most {SUMMARY_MAX} characters.")
    background: str = Field(description="The problem or motivation, from the document.")
    user_story: str = Field(description='"As a <role>, I want <goal>, so that <benefit>."')
    requirements: list[str] = Field(description="Concrete requirements stated in the document.")
    acceptance_criteria: list[str] = Field(min_length=1, description="Testable criteria, one per item.")
    out_of_scope: list[str] = Field(
        default=[], description="Things the document says are not needed now, later, or nice-to-have."
    )
    priority: str | None = Field(default=None, description="One of the allowed priorities, or null.")
    labels: list[str] = Field(default=[], description="Lowercase, no spaces.")
    components: list[str] = Field(default=[], description="Only from the allowed components.")
    source_quotes: list[str] = Field(default=[], description="Up to 3 short exact quotes from the document.")


class ChunkFacts(BaseModel):
    facts: str = Field(description="The ticket-relevant facts from this part, as short bullet points.")


DRAFT_SCHEMAS: dict[str, type[BaseModel]] = {"bug": BugDraft, "feature": FeatureDraft}
