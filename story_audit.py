"""Collect privacy-preserving workflow events and provider-reported usage."""

from dataclasses import dataclass, field

from autogen_core.models import FinishReasons, RequestUsage

from schemas import EditorReview, StoryDraft
from story_text import count_story_words


@dataclass
class ModelCall:
    agent: str
    stage: str
    version: int
    input_tokens: int | None = None
    output_tokens: int | None = None
    status: str = "started"
    elapsed_seconds: float | None = None
    finish_reason: FinishReasons | None = None
    validation_error: dict[str, str] | None = None

    def record_usage(self, usage: RequestUsage | None) -> None:
        # AutoGen normalizes omitted provider usage to two zeros.
        if usage is None or (usage.prompt_tokens == 0 and usage.completion_tokens == 0):
            return
        self.input_tokens = usage.prompt_tokens
        self.output_tokens = usage.completion_tokens


@dataclass
class StoryAudit:
    calls: list[ModelCall] = field(default_factory=list)
    events: list[dict[str, object]] = field(default_factory=list)
    termination_reason: str = "incomplete"
    model_id: str | None = None

    def record(self, event: str, **metadata: object) -> None:
        self.events.append({"event": event, "after_call": len(self.calls), **metadata})

    def record_invalid_reply(self, text: str) -> None:
        """Only an opt-in trace retains raw reply text."""

    def record_draft(self, version: int, stage: str, draft: StoryDraft) -> None:
        self.record("draft", version=version, stage=stage, word_count=count_story_words(draft.story))

    def record_review(self, version: int, stage: str, review: EditorReview) -> None:
        self.record(
            "review",
            version=version,
            stage=stage,
            decision=review.decision,
            score=review.score,
            safe=review.safety.safe,
            usable=review.usable,
            issue_categories=[issue.category for issue in review.issues],
            revision_instruction_count=len(review.revision_instructions),
            preserves_story=getattr(review, "preserves_story", None),
        )

    def as_dict(self) -> dict[str, object]:
        inputs = [call.input_tokens for call in self.calls if call.input_tokens is not None]
        outputs = [call.output_tokens for call in self.calls if call.output_tokens is not None]
        return {
            "model_id": self.model_id,
            "termination_reason": self.termination_reason,
            "calls": [
                {
                    "number": number,
                    "agent": call.agent,
                    "stage": call.stage,
                    "version": call.version,
                    "status": call.status,
                    "input_tokens": call.input_tokens,
                    "output_tokens": call.output_tokens,
                    "finish_reason": call.finish_reason,
                    "validation_error": call.validation_error,
                }
                for number, call in enumerate(self.calls, start=1)
            ],
            "events": self.events,
            "tokens": {
                "reported_input_tokens": sum(inputs) if inputs else None,
                "reported_output_tokens": sum(outputs) if outputs else None,
                "reported_total_tokens": sum(inputs) + sum(outputs) if inputs or outputs else None,
                "calls_with_usage": sum(
                    call.input_tokens is not None or call.output_tokens is not None for call in self.calls
                ),
                "complete": bool(self.calls) and len(inputs) == len(outputs) == len(self.calls),
            },
        }
