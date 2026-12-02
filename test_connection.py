"""Send one Persian prompt when run directly."""

import asyncio
import sys

from autogen_agentchat.agents import AssistantAgent
from autogen_agentchat.messages import TextMessage
from autogen_core.models import ModelFamily
from autogen_ext.models.openai import OpenAIChatCompletionClient
from openai import OpenAIError

from config import LLMConfig, load_config

PROMPT = "در یک جمله، دربارهٔ یک خرگوش مهربان داستانی کوتاه بگو."
TIMEOUT_SECONDS = 30.0


async def run_connection_test(config: LLMConfig) -> int:
    client = OpenAIChatCompletionClient(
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
        max_tokens=256,
        max_retries=0,
        timeout=TIMEOUT_SECONDS,
        include_name_in_message=False,
    )
    try:
        agent = AssistantAgent(
            "connection_check", model_client=client, system_message=None
        )
        async with asyncio.timeout(TIMEOUT_SECONDS):
            result = await agent.run(task=PROMPT)

        reply = result.messages[-1]
        text = reply.content.strip() if isinstance(reply, TextMessage) else ""
        if text:
            print(text)
        else:
            print("The model returned no text.", file=sys.stderr)

        usage = reply.models_usage
        # AutoGen supplies zero counts when the provider omits usage.
        if usage is not None and (usage.prompt_tokens or usage.completion_tokens):
            prompt_tokens = usage.prompt_tokens
            completion_tokens = usage.completion_tokens
            print(
                f"Tokens used: {prompt_tokens} input, {completion_tokens} output, "
                f"{prompt_tokens + completion_tokens} total."
            )
        else:
            print("Token usage unavailable.")
        return 0 if text else 1
    finally:
        await client.close()


def main() -> int:
    try:
        config = load_config()
    except ValueError as error:
        print(error, file=sys.stderr)
        return 1

    try:
        return asyncio.run(run_connection_test(config))
    except (OpenAIError, TimeoutError) as error:
        print(f"Connection check failed ({type(error).__name__}).", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
