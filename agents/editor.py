"""Factory for the story editor."""

from autogen_agentchat.agents import AssistantAgent
from autogen_core.models import ChatCompletionClient

from . import load_prompt


def create_editor(model_client: ChatCompletionClient) -> AssistantAgent:
    return AssistantAgent(
        name="Editor",
        model_client=model_client,
        system_message=load_prompt("editor.txt"),
    )
