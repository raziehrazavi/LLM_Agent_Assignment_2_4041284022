"""Opt-in trace of agent replies for fictional story requests."""

import json
import os
import re
from dataclasses import dataclass, field
from typing import cast

from schemas import EditorReview, StoryDraft
from story_audit import StoryAudit

SECRET_ENV_NAME = re.compile(
    r"(?:^|_)(?:key|secret|token|pass(?:word|wd|phrase)|credentials?|auth(?:orization)?|"
    r"cookie|dsn|database_url|proxy|webhook)(?:_|$)", re.IGNORECASE
)
CREDENTIAL_LINE = re.compile(
    r"(?im)(?<![\w-])(?:authorization|proxy-authorization|authentication|"
    r"x-auth-token|x-access-token|ocp-apim-subscription-key|set-cookie|cookie|"
    r"(?:[\w-]+[-_])?api[-_ ]?key|[\w]+_(?:secret|token|password|credentials?)|database_url)"
    r"(?:\\?[\"'])?[ \t]*[:=][^\r\n]*(?:\r?\n[ \t]+[^\r\n]*)*"
)
CREDENTIAL_TOKEN = re.compile(
    r"(?i)\b(?:(?:bearer|basic)[ \t]+[a-z0-9._~+/=-]+|"
    r"(?:sk[-_]|gh[pousr]_)[a-z0-9_-]{12,})"
)
REDACTED = "[REDACTED]"


def _redact_trace_content[TraceContent](content: TraceContent) -> TraceContent:
    # The provider loader has populated environment settings by this point.
    secrets = {
        value.strip() for name, value in os.environ.items()
        if SECRET_ENV_NAME.search(name) and value.strip()
    }
    variants = secrets | {
        json.dumps(secret, ensure_ascii=ascii_only)[1:-1]
        for secret in secrets for ascii_only in (True, False)
    }
    known_secrets = None
    if variants:
        known_secrets = re.compile("|".join(map(re.escape, sorted(variants, key=len, reverse=True))))

    def redact(value):
        if isinstance(value, str):
            value = CREDENTIAL_LINE.sub(REDACTED, value)
            value = CREDENTIAL_TOKEN.sub(REDACTED, value)
            return known_secrets.sub(REDACTED, value) if known_secrets else value
        if isinstance(value, list):
            return [redact(item) for item in value]
        if isinstance(value, dict):
            return {key: redact(item) for key, item in value.items()}
        return value

    return redact(content)


@dataclass
class StoryTrace(StoryAudit):
    responses: dict[int, dict] = field(default_factory=dict, repr=False)
    invalid_replies: dict[int, str] = field(default_factory=dict, repr=False)

    def record_invalid_reply(self, text: str) -> None:
        self.invalid_replies[len(self.calls)] = text

    def record_draft(self, version: int, stage: str, draft: StoryDraft) -> None:
        super().record_draft(version, stage, draft)
        self.responses[len(self.calls)] = draft.model_dump()

    def record_review(self, version: int, stage: str, review: EditorReview) -> None:
        super().record_review(version, stage, review)
        self.responses[len(self.calls)] = review.model_dump()

    def trace_dict(self, elapsed_seconds: float, storyteller_used: bool | None) -> dict[str, object]:
        trace = self.as_dict()
        content = _redact_trace_content({"responses": self.responses, "invalid_replies": self.invalid_replies})
        calls = cast(list[dict[str, object]], trace["calls"])
        for number, (call, record) in enumerate(zip(self.calls, calls), start=1):
            record["elapsed_seconds"] = call.elapsed_seconds
            record["response"] = content["responses"].get(number)
            if number in self.invalid_replies:
                record["raw_reply"] = content["invalid_replies"][number]

        trace["elapsed_seconds"] = elapsed_seconds
        trace["selected_draft"] = None
        trace["final_selection"] = None
        selection = next((item for item in self.events if item["event"] == "selection"), None)
        if selection is None:
            return trace

        version = selection["version"]
        author_call = next(call for call in calls if call["version"] == version and call["agent"] == "Author")
        trace["selected_draft"] = {
            "version": version, "call": author_call["number"],
            "approved": selection["approved"], "reason": selection["reason"],
        }
        if storyteller_used is not None:
            fallback = next((item for item in self.events if item["event"] == "storyteller_fallback"), None)
            final_call = author_call
            if storyteller_used:
                final_call = next(call for call in calls if call["stage"] == "narration")
            trace["final_selection"] = {
                "source": final_call["agent"], "call": final_call["number"],
                "reason": fallback["reason"] if fallback else "final_review_approved",
            }
        return trace
