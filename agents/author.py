"""Factory for the story author."""

from autogen_agentchat.agents import AssistantAgent
from autogen_core.models import ChatCompletionClient

from . import load_prompt


def create_author(model_client: ChatCompletionClient) -> AssistantAgent:
    return AssistantAgent(
        name="Author",
        model_client=model_client,
        system_message=load_prompt("author.txt"),
    )
