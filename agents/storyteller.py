"""Factory for the read-aloud story editor."""

from autogen_agentchat.agents import AssistantAgent
from autogen_core.models import ChatCompletionClient

from . import load_prompt


def create_storyteller(model_client: ChatCompletionClient) -> AssistantAgent:
    return AssistantAgent(
        name="Storyteller",
        model_client=model_client,
        system_message=load_prompt("storyteller.txt"),
    )
