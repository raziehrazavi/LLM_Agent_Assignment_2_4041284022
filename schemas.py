"""Input and final output contracts for the assignment."""

from typing import Annotated, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

NonBlankText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]


class _StorySchema(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class ChildProfile(_StorySchema):
    first_name: NonBlankText
    age: int = Field(ge=0)
    interests: list[NonBlankText]
    favorite_character: NonBlankText
    reading_level: NonBlankText


class StoryRequest(_StorySchema):
    theme: NonBlankText
    moral: NonBlankText
    setting: NonBlankText
    target_word_count: int = Field(gt=0)
    must_include: list[NonBlankText]
    avoid: list[NonBlankText]


class StoryInput(_StorySchema):
    story_id: NonBlankText
    child: ChildProfile
    story_request: StoryRequest


class StoryOutput(_StorySchema):
    story_id: NonBlankText
    title: NonBlankText
    story: NonBlankText
    moral: NonBlankText
    age_range: NonBlankText


class StoryDraft(_StorySchema):
    title: NonBlankText
    story: NonBlankText
    moral: NonBlankText


class SafetyAssessment(_StorySchema):
    safe: bool
    reason: NonBlankText


class ReviewIssue(_StorySchema):
    category: Literal[
        "personalization", "requirements", "coherence", "age", "safety",
        "creativity", "persian", "read_aloud", "preservation",
    ]
    detail: NonBlankText


class EditorReview(_StorySchema):
    decision: Literal["APPROVE", "REVISE"]
    score: int = Field(ge=0, le=100)
    safety: SafetyAssessment
    usable: bool
    issues: list[ReviewIssue]
    revision_instructions: list[NonBlankText]

    @model_validator(mode="after")
    def check_decision(self) -> Self:
        if self.usable and not self.safety.safe:
            raise ValueError("an unsafe story cannot be usable")
        if self.decision == "APPROVE" and (
            not self.usable or self.issues or self.revision_instructions
        ):
            raise ValueError("approval requires a usable story with no outstanding issues")
        if self.decision == "REVISE" and not (self.issues and self.revision_instructions):
            raise ValueError("revision requires issues and actionable instructions")
        return self


class FinalReview(EditorReview):
    preserves_story: bool
