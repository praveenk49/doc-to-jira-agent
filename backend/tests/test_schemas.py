import pytest
from pydantic import ValidationError

from app.agent.schemas import FeatureDraft


def test_feature_draft_requires_acceptance_criteria():
    with pytest.raises(ValidationError):
        FeatureDraft(
            summary="Export cases to CSV",
            background="Users copy data by hand.",
            user_story="As an admin, I want CSV export, so that I can report.",
            requirements=["Export button"],
            acceptance_criteria=[],
            priority="Medium",
        )
