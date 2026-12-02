"""Build the model client shared by the story agents."""

import os
from collections.abc import AsyncGenerator, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from autogen_core.models import (
    ChatCompletionClient, CreateResult, LLMMessage, ModelCapabilities, ModelFamily, ModelInfo, RequestUsage,
)
from autogen_ext.models.openai import OpenAIChatCompletionClient

from config import LLMConfig, load_config
from story_audit import StoryAudit

EDITOR_MAX_OUTPUT_TOKENS = 1200


class StoryModelClient(ChatCompletionClient):
    """Capture completion metadata before AgentChat converts it to a text message."""

    def __init__(self, client: ChatCompletionClient, audit: StoryAudit) -> None:
        self.client = client
        self.audit = audit

    async def create(
        self, messages: Sequence[LLMMessage], *,
        extra_create_args: Mapping[str, Any] | None = None, **kwargs: Any,
    ) -> CreateResult:
        call = self.audit.calls[-1]
        options = dict(extra_create_args or {})
        if call.agent == "Editor":
            options["max_tokens"] = EDITOR_MAX_OUTPUT_TOKENS
        result = await self.client.create(messages, extra_create_args=options, **kwargs)
        call.finish_reason = result.finish_reason
        call.record_usage(result.usage)
        return result

    def create_stream(self, messages: Sequence[LLMMessage], **kwargs: Any) -> AsyncGenerator[str | CreateResult, None]:
        raise RuntimeError("The story workflow uses non-streaming completions.")

    async def close(self) -> None:
        await self.client.close()

    def actual_usage(self) -> RequestUsage:
        return self.client.actual_usage()

    def total_usage(self) -> RequestUsage:
        return self.client.total_usage()

    def count_tokens(self, messages: Sequence[LLMMessage], **kwargs: Any) -> int:
        return self.client.count_tokens(messages, **kwargs)

    def remaining_tokens(self, messages: Sequence[LLMMessage], **kwargs: Any) -> int:
        return self.client.remaining_tokens(messages, **kwargs)

    @property
    def capabilities(self) -> ModelCapabilities:
        return self.client.capabilities

    @property
    def model_info(self) -> ModelInfo:
        return self.client.model_info


@dataclass(frozen=True)
class ModelLimits:
    max_output_tokens: int = 4096
    timeout_seconds: int = 60
    max_retries: int = 0

    def __post_init__(self) -> None:
        if not 1 <= self.max_output_tokens <= 8192:
            raise ValueError("LLM_MAX_OUTPUT_TOKENS must be between 1 and 8192.")
        if not 1 <= self.timeout_seconds <= 120:
            raise ValueError("LLM_TIMEOUT_SECONDS must be between 1 and 120.")
        if self.max_retries != 0:
            raise ValueError("LLM_MAX_RETRIES must be 0 for the story call limit.")


def load_model_limits() -> ModelLimits:
    def read_int(name: str, default: int) -> int:
        value = os.getenv(name, "").strip()
        try:
            return int(value) if value else default
        except ValueError:
            raise ValueError(f"{name} must be an integer.") from None

    defaults = ModelLimits()
    return ModelLimits(
        max_output_tokens=read_int("LLM_MAX_OUTPUT_TOKENS", defaults.max_output_tokens),
        timeout_seconds=read_int("LLM_TIMEOUT_SECONDS", defaults.timeout_seconds),
        max_retries=read_int("LLM_MAX_RETRIES", defaults.max_retries),
    )


def create_model_client(
    config: LLMConfig | None = None, *, limits: ModelLimits | None = None
) -> OpenAIChatCompletionClient:
    """Build a text-only client. The caller owns and closes it."""
    if config is None:
        config = load_config()
    if limits is None:
        limits = load_model_limits()

    return OpenAIChatCompletionClient(
        model=config.model,
        api_key=config.api_key,
        base_url=config.base_url,
        model_info={
            "family": ModelFamily.UNKNOWN,
            "vision": False,
            "function_calling": False,
            "json_output": False,
            "structured_output": False,
        },
        max_tokens=limits.max_output_tokens,
        max_retries=limits.max_retries,
        timeout=limits.timeout_seconds,
        include_name_in_message=False,
    )
