"""Run the bounded draft, review, revision, and narration workflow."""

import asyncio
import json
from collections.abc import Callable
from dataclasses import dataclass
from time import perf_counter

from autogen_agentchat.agents import AssistantAgent
from autogen_agentchat.messages import TextMessage
from autogen_core import CancellationToken
from autogen_core.models import ChatCompletionClient
from openai import APITimeoutError, OpenAIError
from pydantic import BaseModel, ValidationError

from agent_response import ResponseValidationError, validate_response
from agents.author import create_author
from agents.editor import create_editor
from agents.storyteller import create_storyteller
from config import load_config
from model_client import ModelLimits, StoryModelClient, create_model_client, load_model_limits
from schemas import EditorReview, FinalReview, StoryDraft, StoryInput, StoryOutput
from story_audit import ModelCall, StoryAudit
from story_text import count_story_words

MAX_MODEL_CALLS = 8
MAX_REVISIONS = 2


class WorkflowError(Exception):
    def __init__(self, reason: str, message: str) -> None:
        super().__init__(message)
        self.reason = reason


class AgentCallError(WorkflowError):
    """An interaction failed, so a previously evaluated draft may be used."""


@dataclass(frozen=True)
class StoryAgents:
    author: AssistantAgent
    editor: AssistantAgent
    storyteller: AssistantAgent


def create_agents(model_client: ChatCompletionClient) -> StoryAgents:
    """Create three agents with separate contexts and one caller-owned client."""
    return StoryAgents(
        author=create_author(model_client),
        editor=create_editor(model_client),
        storyteller=create_storyteller(model_client),
    )


@dataclass(frozen=True)
class EvaluatedDraft:
    version: int
    draft: StoryDraft
    review: EditorReview

    @property
    def can_use(self) -> bool:
        return self.review.safety.safe and self.review.usable


@dataclass(frozen=True)
class StoryRun:
    output: StoryOutput
    evaluated_drafts: tuple[EvaluatedDraft, ...]
    selected: EvaluatedDraft
    storyteller_used: bool


@dataclass(frozen=True)
class Interactions:
    audit: StoryAudit
    timeout_seconds: int

    async def call[Reply: BaseModel](
        self, agent: AssistantAgent, stage: str, version: int, schema: type[Reply], **data: object
    ) -> Reply:
        if len(self.audit.calls) >= MAX_MODEL_CALLS:
            raise WorkflowError("call_limit", "The story reached its eight-call model limit.")

        # Each factory creates a non-streaming agent with no tools or handoffs.
        # Each run therefore makes at most one completion call.
        call = ModelCall(agent=agent.name, stage=stage, version=version)
        self.audit.calls.append(call)
        task = json.dumps({"stage": stage, **data}, ensure_ascii=False)
        started = perf_counter()
        try:
            async with asyncio.timeout(self.timeout_seconds):
                result = await agent.run(task=task, output_task_messages=False)
        except (OpenAIError, TimeoutError, ValueError, IndexError) as error:
            call.status = "request_failed"
            if isinstance(error, (APITimeoutError, TimeoutError)):
                raise AgentCallError("timeout", f"{agent.name} timed out during {stage}.") from None
            raise AgentCallError("model_request_failed", f"{agent.name} could not complete {stage}.") from None
        finally:
            call.elapsed_seconds = perf_counter() - started

        reply = result.messages[-1] if result.messages else None
        text = reply.content if isinstance(reply, TextMessage) and reply.source == agent.name else None
        try:
            response = validate_response(text, schema, call.finish_reason)
        except ResponseValidationError as error:
            call.status = "invalid_response"
            call.validation_error = {"code": error.code, "message": str(error)}
            if text is not None:
                self.audit.record_invalid_reply(text)
            reason = "truncated_response" if error.code == "truncated_response" else "invalid_response"
            raise AgentCallError(
                reason, f"{agent.name} returned invalid output during {stage}. {error}"
            ) from None

        call.status = "validated"
        return response


def _select_best(
    evaluated: list[EvaluatedDraft], audit: StoryAudit, reason: str, error: AgentCallError | None = None
) -> EvaluatedDraft:
    best = max((item for item in evaluated if item.can_use), key=lambda item: item.review.score, default=None)
    if best is None:
        if error is not None:
            raise error
        raise WorkflowError("no_safe_draft", "The Editor found no safe, usable draft.")
    audit.record("selection", version=best.version, approved=False, reason=reason)
    return best


def _build_output(story_input: StoryInput, draft: StoryDraft) -> StoryOutput:
    age = story_input.child.age
    age_range = f"{max(0, age - 1)}-{age + 1}"
    return StoryOutput.model_validate(
        {**draft.model_dump(), "story_id": story_input.story_id, "age_range": age_range}
    )


def _length_metadata(story_input: StoryInput, draft: StoryDraft) -> dict[str, int]:
    return {
        "actual_word_count": count_story_words(draft.story),
        "target_word_count": story_input.story_request.target_word_count,
    }


async def _draft_and_review(
    agents: StoryAgents, interactions: Interactions, story_input: StoryInput
) -> tuple[EvaluatedDraft, tuple[EvaluatedDraft, ...]]:
    audit = interactions.audit
    requirements = story_input.model_dump()
    evaluated: list[EvaluatedDraft] = []
    for version in range(1, MAX_REVISIONS + 2):
        author_stage = "draft" if version == 1 else "revision"
        payload: dict[str, object] = {"requirements": requirements}
        if evaluated:
            payload["draft"] = evaluated[-1].draft.model_dump()
            payload["review"] = evaluated[-1].review.model_dump()
            audit.record("revision_requested", version=version, previous_version=version - 1)

        try:
            draft = await interactions.call(agents.author, author_stage, version, StoryDraft, **payload)
            audit.record_draft(version, author_stage, draft)
            _build_output(story_input, draft)
            review = await interactions.call(
                agents.editor, "draft_review", version, EditorReview,
                requirements=requirements, draft=draft.model_dump(), output_schema_validated=True,
                workflow_metadata=_length_metadata(story_input, draft),
            )
        except AgentCallError as error:
            if version == MAX_REVISIONS + 1:
                audit.record("revision_limit_reached", revisions=MAX_REVISIONS)
            selected = _select_best(evaluated, audit, error.reason, error)
            return selected, tuple(evaluated)

        item = EvaluatedDraft(version, draft, review)
        evaluated.append(item)
        audit.record_review(version, "draft_review", review)
        if review.decision == "APPROVE":
            audit.record("selection", version=version, approved=True, reason="editor_approval")
            return item, tuple(evaluated)

    audit.record("revision_limit_reached", revisions=MAX_REVISIONS)
    return _select_best(evaluated, audit, "revision_limit_reached"), tuple(evaluated)


async def _narrate(
    agents: StoryAgents, interactions: Interactions, story_input: StoryInput, selected: EvaluatedDraft
) -> StoryDraft | None:
    audit = interactions.audit
    requirements = story_input.model_dump()
    version = selected.version
    try:
        polished = await interactions.call(
            agents.storyteller, "narration", version, StoryDraft,
            requirements=requirements, draft=selected.draft.model_dump(),
        )
        audit.record_draft(version, "narration", polished)
        if "".join(polished.story.split()) == "".join(selected.draft.story.split()):
            comparison = "identical" if polished.story == selected.draft.story else "whitespace_only"
            audit.record("narration_no_improvement", version=version, comparison=comparison)
            audit.record("storyteller_fallback", version=version, reason="narration_no_improvement")
            return None

        _build_output(story_input, polished)
        # The final Editor sees both texts but no earlier scores or decisions.
        await agents.editor.on_reset(CancellationToken())
        review = await interactions.call(
            agents.editor, "final_review", version, FinalReview,
            requirements=requirements, draft=polished.model_dump(), selected_draft=selected.draft.model_dump(),
            output_schema_validated=True,
            workflow_metadata=_length_metadata(story_input, polished),
        )
    except AgentCallError as error:
        audit.record("storyteller_fallback", version=version, reason=error.reason)
        return None

    audit.record_review(version, "final_review", review)
    if review.decision == "APPROVE" and review.preserves_story and polished.moral == selected.draft.moral:
        return polished

    reason = "moral_changed" if polished.moral != selected.draft.moral else "final_review_rejected"
    audit.record("storyteller_fallback", version=version, reason=reason)
    return None


def _validate_input(data: object) -> StoryInput:
    try:
        return StoryInput.model_validate(data)
    except ValidationError as error:
        known_fields = {
            "story_id", "child", "story_request", "first_name", "age", "interests", "favorite_character",
            "reading_level", "theme", "moral", "setting", "target_word_count", "must_include", "avoid",
        }
        problems = []
        for issue in error.errors(include_input=False, include_context=False, include_url=False)[:5]:
            location = ".".join(
                str(part) if isinstance(part, int) or part in known_fields else "<extra>"
                for part in issue["loc"]
            ) or "input"
            problems.append(f"{location} ({issue['type']})")
        raise WorkflowError("invalid_input", f"Invalid story input: {', '.join(problems)}.") from None


async def generate_story(
    data: object, audit: StoryAudit, *, client_factory: Callable[[], ChatCompletionClient] | None = None
) -> StoryRun:
    """Validate a request, run fresh agents, and close the shared client on every path."""
    try:
        story_input = _validate_input(data)
        limits = ModelLimits()
        if client_factory is None:
            try:
                config = load_config()
                if config.api_key not in config.model:
                    audit.model_id = config.model
                limits = load_model_limits()
            except ValueError as error:
                raise WorkflowError("invalid_configuration", str(error)) from None
            client = create_model_client(config, limits=limits)
        else:
            client = client_factory()

        client = StoryModelClient(client, audit)
        try:
            agents = create_agents(client)
            interactions = Interactions(audit, limits.timeout_seconds)
            selected, evaluated = await _draft_and_review(agents, interactions, story_input)
            polished = await _narrate(agents, interactions, story_input, selected)
            draft = polished if polished is not None else selected.draft
            output = _build_output(story_input, draft)
        finally:
            await client.close()
    except WorkflowError as error:
        audit.termination_reason = error.reason
        raise

    audit.termination_reason = "completed" if polished is not None else "completed_with_draft_fallback"
    return StoryRun(output, evaluated, selected, polished is not None)
