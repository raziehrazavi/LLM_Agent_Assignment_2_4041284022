import os
import re
import tempfile
import unittest
from contextlib import ExitStack
from pathlib import Path
from unittest.mock import patch

from autogen_agentchat.agents import AssistantAgent

from agents import load_prompt
from config import LLMConfig
from model_client import create_model_client, load_model_limits
from orchestrator import create_agents
from schemas import EditorReview, FinalReview

ROLES = ("author", "editor", "storyteller")
OFFLINE_CONFIG = LLMConfig(
    api_key="unused-test-placeholder",
    base_url="https://provider.invalid/v1",
    model="offline-model",
)


class PromptTests(unittest.TestCase):
    def test_role_prompts_are_distinct_persian_text(self) -> None:
        prompts = [load_prompt(f"{role}.txt") for role in ROLES]

        self.assertEqual(len(set(prompts)), len(ROLES))
        for prompt, role_text in zip(prompts, ("نویسنده", "ویراستار", "قصه‌گو")):
            with self.subTest(role=role_text):
                self.assertIn(role_text, prompt)

    def test_rejects_blank_prompt(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            prompt_dir = Path(directory)
            (prompt_dir / "blank.txt").write_text(" \n", encoding="utf-8")

            with patch("agents.PROMPTS_DIR", prompt_dir):
                with self.assertRaisesRegex(ValueError, "blank.txt"):
                    load_prompt("blank.txt")

    def test_editor_prompt_has_a_valid_full_template_for_each_stage(self) -> None:
        prompt = load_prompt("editor.txt")
        draft_review, final_review = re.findall(r"^\{\n.*?^\}", prompt, flags=re.MULTILINE | re.DOTALL)

        self.assertEqual(EditorReview.model_validate_json(draft_review).decision, "REVISE")
        self.assertTrue(FinalReview.model_validate_json(final_review).preserves_story)

    def test_editor_prompt_uses_the_nine_assignment_rubric_weights(self) -> None:
        prompt = load_prompt("editor.txt")
        weights = [int(value) for value in re.findall(r"^- (\d+) امتیاز", prompt, flags=re.MULTILINE)]

        self.assertEqual(weights, [20, 15, 15, 15, 10, 10, 5, 5, 5])


class ModelClientTests(unittest.TestCase):
    def test_factory_forwards_loaded_provider_settings(self) -> None:
        with (
            patch("model_client.load_config", return_value=OFFLINE_CONFIG) as load,
            patch("model_client.OpenAIChatCompletionClient") as constructor,
        ):
            client = create_model_client()

        load.assert_called_once_with()
        constructor.assert_called_once()
        self.assertIs(client, constructor.return_value)
        options = constructor.call_args.kwargs
        self.assertEqual(options["api_key"], OFFLINE_CONFIG.api_key)
        self.assertEqual(options["base_url"], OFFLINE_CONFIG.base_url)
        self.assertEqual(options["model"], OFFLINE_CONFIG.model)
        self.assertEqual(options["max_retries"], 0)

    def test_story_limits_are_forwarded_to_the_client(self) -> None:
        with (
            patch.dict(os.environ, {
                "LLM_MAX_OUTPUT_TOKENS": "2048", "LLM_TIMEOUT_SECONDS": "45", "LLM_MAX_RETRIES": "0",
            }),
            patch("model_client.OpenAIChatCompletionClient") as constructor,
        ):
            create_model_client(OFFLINE_CONFIG)

        options = constructor.call_args.kwargs
        self.assertEqual((options["max_tokens"], options["timeout"], options["max_retries"]), (2048, 45, 0))

    def test_story_limits_reject_retries_and_out_of_bounds_settings(self) -> None:
        defaults = {"LLM_MAX_OUTPUT_TOKENS": "4096", "LLM_TIMEOUT_SECONDS": "60", "LLM_MAX_RETRIES": "0"}
        for setting, value in (
            ("LLM_MAX_OUTPUT_TOKENS", "8193"),
            ("LLM_TIMEOUT_SECONDS", "121"),
            ("LLM_MAX_RETRIES", "1"),
            ("LLM_TIMEOUT_SECONDS", "invalid"),
        ):
            with self.subTest(setting=setting, value=value), patch.dict(os.environ, {**defaults, setting: value}):
                with self.assertRaisesRegex(ValueError, setting):
                    load_model_limits()


class AgentConstructionTests(unittest.IsolatedAsyncioTestCase):
    async def test_agents_share_one_client_and_keep_separate_contexts(self) -> None:
        client = create_model_client(OFFLINE_CONFIG)
        self.addAsyncCleanup(client.close)

        with ExitStack() as checks:
            create = checks.enter_context(patch.object(client, "create"))
            stream = checks.enter_context(patch.object(client, "create_stream"))
            constructors = {
                role: checks.enter_context(
                    patch(f"agents.{role}.AssistantAgent", wraps=AssistantAgent)
                )
                for role in ROLES
            }

            agents = create_agents(client)

            create.assert_not_called()
            stream.assert_not_called()
            for role, constructor in constructors.items():
                with self.subTest(role=role):
                    agent = getattr(agents, role)
                    self.assertIsInstance(agent, AssistantAgent)
                    self.assertEqual(agent.name, role.capitalize())
                    constructor.assert_called_once_with(
                        name=agent.name,
                        model_client=client,
                        system_message=load_prompt(f"{role}.txt"),
                    )

        contexts = {id(getattr(agents, role).model_context) for role in ROLES}
        self.assertEqual(len(contexts), len(ROLES))
