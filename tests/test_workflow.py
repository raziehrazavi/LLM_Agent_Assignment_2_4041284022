import json
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, Mock, patch

from autogen_core.models import CreateResult, FinishReasons, RequestUsage, UserMessage
from autogen_ext.models.replay import ReplayChatCompletionClient
from openai.resources.chat.completions import AsyncCompletions
from openai.types.chat import ChatCompletion

from config import LLMConfig
from model_client import EDITOR_MAX_OUTPUT_TOKENS, ModelLimits, create_model_client
from orchestrator import MAX_MODEL_CALLS, WorkflowError, generate_story
from story_audit import StoryAudit
from story_trace import StoryTrace

EXAMPLE = Path(__file__).resolve().parents[1] / "examples" / "arad_input.json"
FINAL_FIELDS = {"story_id", "title", "story", "moral", "age_range"}


def example_data() -> dict:
    return json.loads(EXAMPLE.read_text(encoding="utf-8"))


def draft(version: int) -> dict:
    return {
        "title": f"عنوان آزمایشی نسخهٔ {version}",
        "story": f"متن ثابت آزمایشی نسخهٔ {version}",
        "moral": "پیام اخلاقی آزمایشی",
    }


def review(*, decision="APPROVE", score=90, safe=True, usable=True, preserves_story=None) -> dict:
    revision = decision == "REVISE"
    value = {
        "decision": decision,
        "score": score,
        "safety": {"safe": safe, "reason": "ارزیابی آزمایشی آراد"},
        "usable": usable,
        "issues": [{"category": "safety" if not safe else "read_aloud", "detail": "ایراد آزمایشی آراد"}]
        if revision else [],
        "revision_instructions": ["بازخورد آزمایشی آراد"] if revision else [],
    }
    if preserves_story is not None:
        value["preserves_story"] = preserves_story
    return value


def completion(
    value: dict | str, tokens: tuple[int, int] = (11, 7), *, fenced=False, finish_reason: FinishReasons = "stop"
) -> CreateResult:
    content = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)
    if fenced:
        content = f"```json\n{content}\n```"
    return CreateResult(
        finish_reason=finish_reason, content=content, usage=RequestUsage(*tokens), cached=False
    )


def replay(*responses: dict | str | CreateResult) -> ReplayChatCompletionClient:
    client = ReplayChatCompletionClient(
        [reply if isinstance(reply, CreateResult) else completion(reply) for reply in responses]
    )
    client.close = AsyncMock(wraps=client.close)
    return client


def last_task(client: ReplayChatCompletionClient, call_index: int) -> dict:
    message = client.create_calls[call_index]["messages"][-1]
    assert isinstance(message, UserMessage)
    return json.loads(message.content)


class WorkflowTests(unittest.IsolatedAsyncioTestCase):
    async def test_immediate_approval_uses_four_model_calls(self) -> None:
        data = example_data()
        fenced_review = f"~~~JSON\n{json.dumps(review(preserves_story=True))}\n~~~"
        client = replay(completion(draft(1), fenced=True), review(), draft(4), fenced_review)
        audit = StoryAudit()

        result = await generate_story(data, audit, client_factory=lambda: client)

        self.assertEqual(len(client.create_calls), 4)
        self.assertEqual([call.agent for call in audit.calls], ["Author", "Editor", "Storyteller", "Editor"])
        self.assertEqual(last_task(client, 1)["requirements"], data)
        self.assertEqual(last_task(client, 1)["draft"], draft(1))
        self.assertEqual(last_task(client, 3)["draft"], draft(4))
        self.assertEqual(last_task(client, 3)["selected_draft"], draft(1))
        self.assertEqual(result.output.title, draft(4)["title"])
        self.assertEqual(set(result.output.model_dump()), FINAL_FIELDS)
        self.assertEqual(result.output.age_range, "6-8")
        self.assertEqual(audit.termination_reason, "completed")
        self.assertTrue(all(call["json_output"] is None and not call["tools"] for call in client.create_calls))
        self.assertEqual([call["extra_create_args"] for call in client.create_calls], [
            {}, {"max_tokens": EDITOR_MAX_OUTPUT_TOKENS}, {}, {"max_tokens": EDITOR_MAX_OUTPUT_TOKENS},
        ])
        client.close.assert_awaited_once()

    async def test_age_range_uses_ascii_digits_and_retains_the_zero_floor(self) -> None:
        for age, expected in ((0, "0-1"), (5, "4-6"), (9, "8-10")):
            with self.subTest(age=age):
                data = example_data()
                data["child"]["age"] = age
                client = replay(draft(1), review(), draft(1))

                result = await generate_story(data, StoryAudit(), client_factory=lambda: client)

                self.assertEqual(result.output.age_range, expected)

    async def test_one_revision_uses_six_calls_and_passes_actual_feedback(self) -> None:
        revised = review(decision="REVISE", score=60)
        client = replay(draft(1), revised, draft(2), review(), draft(4), review(preserves_story=True))

        result = await generate_story(example_data(), StoryAudit(), client_factory=lambda: client)

        self.assertEqual(len(client.create_calls), 6)
        self.assertEqual(last_task(client, 2)["draft"], draft(1))
        self.assertEqual(last_task(client, 2)["review"], revised)
        self.assertEqual([item.review.score for item in result.evaluated_drafts], [60, 90])
        self.assertEqual(result.selected.version, 2)

    async def test_editor_receives_python_length_for_each_draft_and_final_review(self) -> None:
        data = example_data()
        data["story_request"]["target_word_count"] = 37
        initial = {**draft(1), "story": "آراد،ربات را دید."}
        revised = {**draft(2), "story": "آراد گفت: «می‌روم.»\nربات آمد."}
        narrated = {**draft(4), "story": "آراد گفت: «می‌روم.»\nربات آرام آمد."}
        client = replay(initial, review(decision="REVISE"), revised, review(), narrated, review(preserves_story=True))
        audit = StoryAudit()

        result = await generate_story(data, audit, client_factory=lambda: client)

        self.assertEqual(len(client.create_calls), 6)
        for call_index, expected in ((1, 4), (3, 5), (5, 6)):
            task = last_task(client, call_index)
            self.assertEqual(task["workflow_metadata"], {"actual_word_count": expected, "target_word_count": 37})
        self.assertEqual([event["word_count"] for event in audit.events if event["event"] == "draft"], [4, 5, 6])
        self.assertTrue(result.storyteller_used)
        self.assertEqual(set(result.output.model_dump()), FINAL_FIELDS)

    async def test_two_revisions_use_eight_calls(self) -> None:
        revised = review(decision="REVISE")
        client = replay(draft(1), revised, draft(2), revised, draft(3), review(), draft(4), review(preserves_story=True))

        result = await generate_story(example_data(), StoryAudit(), client_factory=lambda: client)

        self.assertEqual(len(client.create_calls), MAX_MODEL_CALLS)
        self.assertEqual(result.selected.version, 3)
        self.assertTrue(result.storyteller_used)

    async def test_revision_limit_selects_highest_scoring_safe_usable_draft(self) -> None:
        client = replay(
            draft(1), review(decision="REVISE", score=84),
            draft(2), review(decision="REVISE", score=94, safe=False, usable=False),
            draft(3), review(decision="REVISE", score=70),
            draft(4), review(preserves_story=True),
        )
        audit = StoryAudit()

        result = await generate_story(example_data(), audit, client_factory=lambda: client)

        self.assertEqual(len(client.create_calls), 8)
        self.assertEqual(result.selected.version, 1)
        self.assertEqual(result.selected.review.decision, "REVISE")
        self.assertEqual(last_task(client, 6)["draft"], draft(1))
        selection = next(event for event in audit.events if event["event"] == "selection")
        self.assertEqual(selection["reason"], "revision_limit_reached")
        self.assertIs(selection["approved"], False)

    async def test_final_rejection_returns_evaluated_draft(self) -> None:
        client = replay(
            draft(1), review(), draft(4),
            review(decision="REVISE", safe=False, usable=False, preserves_story=False),
        )
        audit = StoryAudit()

        result = await generate_story(example_data(), audit, client_factory=lambda: client)

        self.assertFalse(result.storyteller_used)
        self.assertEqual(result.output.story, draft(1)["story"])
        self.assertEqual(len(client.create_calls), 4)
        self.assertEqual(audit.termination_reason, "completed_with_draft_fallback")

    async def test_identical_narration_keeps_original_without_another_model_call(self) -> None:
        author = draft(1)
        client = replay(author, review(score=95), author)
        audit = StoryTrace()

        result = await generate_story(example_data(), audit, client_factory=lambda: client)

        self.assertEqual(len(client.create_calls), 3)
        self.assertFalse(result.storyteller_used)
        self.assertEqual(result.output.story, author["story"])
        self.assertIn({
            "event": "narration_no_improvement", "after_call": 3, "version": 1, "comparison": "identical",
        }, audit.events)
        self.assertEqual(audit.events[-1]["reason"], "narration_no_improvement")
        self.assertEqual(audit.termination_reason, "completed_with_draft_fallback")
        self.assertEqual(audit.trace_dict(1.0, result.storyteller_used)["final_selection"], {
            "source": "Author", "call": 1, "reason": "narration_no_improvement",
        })

    async def test_whitespace_only_narration_ignores_title_changes(self) -> None:
        author = {**draft(1), "story": "آراد گفت: «آماده‌ام!»"}
        narrated = {**author, "title": draft(2)["title"], "story": "آراد\nگفت :\u00a0«آماده‌ام!»"}
        client = replay(author, review(), narrated)
        audit = StoryAudit()

        result = await generate_story(example_data(), audit, client_factory=lambda: client)

        self.assertEqual(len(client.create_calls), 3)
        self.assertFalse(result.storyteller_used)
        self.assertEqual(result.output.story, author["story"])
        self.assertEqual(result.output.title, author["title"])
        self.assertIn({
            "event": "narration_no_improvement", "after_call": 3, "version": 1, "comparison": "whitespace_only",
        }, audit.events)

    async def test_meaningful_narration_gets_fresh_final_review_without_prior_scores(self) -> None:
        author = {**draft(1), "story": "آراد کلید را چرخاند. ربات گفت: چراغ روشن شد."}
        narrated = {**author, "story": "آراد کلید را چرخاند. تق! چراغ روشن شد. ربات گفت: «روشن شد، آراد!»"}
        client = replay(author, review(score=95), narrated, review(score=95, preserves_story=True))
        audit = StoryAudit()

        result = await generate_story(example_data(), audit, client_factory=lambda: client)

        self.assertEqual(len(client.create_calls), 4)
        self.assertTrue(result.storyteller_used)
        self.assertEqual(result.output.story, narrated["story"])
        self.assertEqual(set(result.output.model_dump()), FINAL_FIELDS)
        self.assertEqual(len(client.create_calls[-1]["messages"]), 2)
        final_task = last_task(client, 3)
        self.assertEqual(final_task["selected_draft"], author)
        self.assertEqual(final_task["draft"], narrated)
        self.assertNotIn("score", final_task)
        self.assertNotIn("review", final_task)
        self.assertTrue(last_task(client, 1)["output_schema_validated"])
        self.assertTrue(final_task["output_schema_validated"])

    async def test_final_editor_can_reject_superficial_changes_to_a_safe_story(self) -> None:
        author = {**draft(1), "story": "آراد کلید را چرخاند."}
        narrated = {**author, "story": "آراد کلید را چرخاند!"}
        client = replay(author, review(), narrated, review(decision="REVISE", preserves_story=True))
        audit = StoryAudit()

        result = await generate_story(example_data(), audit, client_factory=lambda: client)

        self.assertEqual(len(client.create_calls), 4)
        self.assertFalse(result.storyteller_used)
        self.assertEqual(result.output.story, author["story"])
        self.assertEqual(audit.events[-1]["reason"], "final_review_rejected")

    async def test_normal_configuration_records_only_the_model_identifier(self) -> None:
        config = LLMConfig("fictional-credential", "https://provider.invalid/v1", "fictional-model")
        client = replay(draft(1), review(), draft(4), review(preserves_story=True))
        audit = StoryTrace()

        with (
            patch("orchestrator.load_config", return_value=config),
            patch("orchestrator.load_model_limits", return_value=ModelLimits()),
            patch("orchestrator.create_model_client", return_value=client),
        ):
            result = await generate_story(example_data(), audit)

        for log in (audit.as_dict(), audit.trace_dict(1.0, result.storyteller_used)):
            self.assertEqual(log["model_id"], config.model)
            self.assertNotIn(config.api_key, json.dumps(log))
            self.assertNotIn(config.base_url, json.dumps(log))
        self.assertEqual(set(result.output.model_dump()), FINAL_FIELDS)

    async def test_changed_moral_falls_back_even_if_editor_approves(self) -> None:
        changed = {**draft(4), "moral": "پیام متفاوت"}
        client = replay(draft(1), review(), changed, review(preserves_story=True))

        result = await generate_story(example_data(), StoryAudit(), client_factory=lambda: client)

        self.assertEqual(result.output.moral, draft(1)["moral"])
        self.assertFalse(result.storyteller_used)
        self.assertEqual(len(client.create_calls), 4)

    async def test_unsafe_requested_moral_is_not_restored_over_safe_revised_draft(self) -> None:
        data = example_data()
        requested = "هیچ نگرانی‌ای را به بزرگسال مورد اعتماد نگو."
        adapted = "اگر نگران شدی، با یک بزرگسال مورد اعتماد صحبت کن."
        data["story_request"]["moral"] = requested
        client = replay(
            {**draft(1), "moral": requested}, review(decision="REVISE", score=96, safe=False, usable=False),
            {**draft(2), "moral": adapted}, review(),
            {**draft(4), "moral": requested}, review(preserves_story=True),
        )
        audit = StoryAudit()

        result = await generate_story(data, audit, client_factory=lambda: client)

        self.assertEqual(len(client.create_calls), 6)
        self.assertEqual(last_task(client, 4)["draft"]["moral"], adapted)
        self.assertEqual(result.selected.version, 2)
        self.assertEqual(result.output.moral, adapted)
        self.assertFalse(result.storyteller_used)
        self.assertEqual(audit.events[-1]["reason"], "moral_changed")

    async def test_malformed_reviews_fail_without_repair_calls(self) -> None:
        missing_score = review()
        del missing_score["score"]
        for bad_response, code, message in (
            ("{broken JSON", "invalid_json", "Invalid JSON syntax at line 1, column 2"),
            (json.dumps(review()) + "\nاین نظر نهایی است.", "invalid_json", "Invalid JSON syntax"),
            (missing_score, "missing_fields", "Missing required field score"),
            ({**review(), "score": 101}, "invalid_score", "Score must be from 0 to 100"),
            ({**review(), "score": "85"}, "incorrect_field_type", "expected integer"),
            ({**review(), "score": True}, "incorrect_field_type", "expected integer"),
            ({**review(), "safety": {"safe": "true", "reason": "نظر آزمایشی"}},
             "incorrect_field_type", "safety.safe (expected boolean)"),
            ({**review(), "decision": "MAYBE"}, "invalid_decision", "Invalid decision (expected APPROVE or REVISE)"),
            ({**review(), "decision": False}, "incorrect_field_type", "decision (expected string)"),
            (review(safe=False, usable=False), "inconsistent_review", "Review violates approval"),
            ('{"decision": "REVISE", "decision": "APPROVE"}', "invalid_json", "Duplicate JSON keys"),
            ({**review(), "unexpected-field-value": "arbitrary"}, "unexpected_fields", "<unexpected key>"),
        ):
            with self.subTest(code=code, message=message):
                client = replay(draft(1), bad_response)
                audit = StoryAudit()

                with self.assertRaises(WorkflowError) as failure:
                    await generate_story(example_data(), audit, client_factory=lambda: client)

                self.assertEqual(len(client.create_calls), 2)
                self.assertEqual(audit.termination_reason, "invalid_response")
                self.assertEqual(audit.calls[-1].input_tokens, 11)
                self.assertEqual(audit.calls[-1].validation_error["code"], code)
                self.assertIn(message, str(failure.exception))
                self.assertNotIn("unexpected-field-value", str(failure.exception))
                client.close.assert_awaited_once()

    async def test_short_incomplete_second_review_stops_when_first_draft_is_unusable(self) -> None:
        second_review = '{"decision":"APPROVE","score":93,"safety":{"safe":true,"reason":"ایمن است."}'
        client = replay(
            draft(1), review(decision="REVISE", score=85, usable=False), draft(2),
            completion(second_review, (2845, 90), finish_reason="unknown"),
        )
        audit = StoryAudit()

        with self.assertRaisesRegex(WorkflowError, "Invalid JSON syntax"):
            await generate_story(example_data(), audit, client_factory=lambda: client)

        self.assertEqual(len(client.create_calls), 4)
        self.assertEqual(audit.calls[-1].finish_reason, "unknown")
        self.assertEqual(audit.calls[-1].output_tokens, 90)
        self.assertEqual(audit.calls[-1].validation_error["code"], "invalid_json")

    async def test_length_finish_reason_identifies_truncation_even_for_complete_json(self) -> None:
        for content in ('{"decision":"APPROVE"', review()):
            with self.subTest(complete_json=isinstance(content, dict)):
                client = replay(draft(1), completion(content, (999, 1200), finish_reason="length"))
                audit = StoryAudit()

                with self.assertRaisesRegex(WorkflowError, "Response was truncated"):
                    await generate_story(example_data(), audit, client_factory=lambda: client)

                self.assertEqual(audit.calls[-1].finish_reason, "length")
                self.assertEqual(audit.calls[-1].validation_error["code"], "truncated_response")
                self.assertEqual(audit.termination_reason, "truncated_response")
                self.assertEqual(len(client.create_calls), 2)

    async def test_truncated_final_review_falls_back_to_safe_draft_without_retry(self) -> None:
        client = replay(draft(1), review(), draft(4), completion("{", finish_reason="length"))
        audit = StoryAudit()

        result = await generate_story(example_data(), audit, client_factory=lambda: client)

        self.assertEqual(result.output.story, draft(1)["story"])
        self.assertFalse(result.storyteller_used)
        self.assertEqual(audit.events[-1]["reason"], "truncated_response")
        self.assertEqual(len(client.create_calls), 4)

    async def test_openai_compatible_client_forwards_editor_cap_and_length_finish_reason(self) -> None:
        config = LLMConfig("offline-test-placeholder", "https://provider.invalid/v1", "offline-model")
        client = create_model_client(config, limits=ModelLimits(max_output_tokens=2048))
        audit = StoryAudit()
        responses = [
            ChatCompletion.model_validate({
                "id": "offline-completion", "created": 0, "model": config.model, "object": "chat.completion",
                "choices": [{
                    "index": 0, "finish_reason": finish,
                    "message": {"role": "assistant", "content": content},
                }],
            })
            for finish, content in (("stop", json.dumps(draft(1))), ("length", '{"decision":"REVISE"'))
        ]

        with patch.object(AsyncCompletions, "create", new_callable=AsyncMock, side_effect=responses) as sdk_create:
            with self.assertRaisesRegex(WorkflowError, "Response was truncated"):
                await generate_story(example_data(), audit, client_factory=lambda: client)

        self.assertEqual([call.kwargs["max_tokens"] for call in sdk_create.await_args_list],
                         [2048, EDITOR_MAX_OUTPUT_TOKENS])
        self.assertEqual(audit.calls[-1].finish_reason, "length")
        self.assertEqual(audit.calls[-1].validation_error["code"], "truncated_response")

    async def test_invalid_initial_draft_stops_after_one_call(self) -> None:
        client = replay({"title": "آزمایش", "story": "متن آزمایش"})

        with self.assertRaisesRegex(WorkflowError, "Author returned invalid"):
            await generate_story(example_data(), StoryAudit(), client_factory=lambda: client)

        self.assertEqual(len(client.create_calls), 1)
        client.close.assert_awaited_once()

    async def test_invalid_revision_can_use_previously_reviewed_draft(self) -> None:
        client = replay(draft(1), review(decision="REVISE"), "{‌bad", draft(4), review(preserves_story=True))
        audit = StoryAudit()

        result = await generate_story(example_data(), audit, client_factory=lambda: client)

        self.assertEqual(result.selected.version, 1)
        self.assertEqual(len(client.create_calls), 5)
        self.assertEqual(audit.calls[2].status, "invalid_response")

    async def test_invalid_narration_or_final_review_falls_back_without_repair(self) -> None:
        for responses, count in ((["invalid"], 3), ([draft(4), review()], 4)):
            with self.subTest(responses=responses):
                client = replay(draft(1), review(), *responses)

                result = await generate_story(example_data(), StoryAudit(), client_factory=lambda: client)

                self.assertFalse(result.storyteller_used)
                self.assertEqual(result.output.title, draft(1)["title"])
                self.assertEqual(len(client.create_calls), count)

    async def test_timeout_is_controlled_without_retrying(self) -> None:
        client = replay()
        client.create = AsyncMock(side_effect=TimeoutError)
        audit = StoryAudit()

        with self.assertRaisesRegex(WorkflowError, "Author timed out"):
            await generate_story(example_data(), audit, client_factory=lambda: client)

        self.assertEqual(audit.termination_reason, "timeout")
        self.assertEqual(audit.calls[0].status, "request_failed")
        client.create.assert_awaited_once()
        client.close.assert_awaited_once()

    async def test_no_safe_usable_draft_stops_before_narration(self) -> None:
        unsafe = review(decision="REVISE", safe=False, usable=False)
        unusable = review(decision="REVISE", safe=True, usable=False)
        client = replay(draft(1), unsafe, draft(2), unusable, draft(3), unsafe)
        audit = StoryAudit()

        with self.assertRaisesRegex(WorkflowError, "no safe, usable draft"):
            await generate_story(example_data(), audit, client_factory=lambda: client)

        self.assertEqual(len(client.create_calls), 6)
        self.assertEqual(audit.termination_reason, "no_safe_draft")
        client.close.assert_awaited_once()

    async def test_invalid_input_creates_no_client(self) -> None:
        data = example_data()
        data["child"]["age"] = "7"
        factory = Mock()
        audit = StoryAudit()

        with self.assertRaisesRegex(WorkflowError, r"child\.age"):
            await generate_story(data, audit, client_factory=factory)

        self.assertEqual(audit.termination_reason, "invalid_input")
        self.assertEqual(audit.calls, [])
        factory.assert_not_called()

    async def test_hard_budget_blocks_ninth_call_independent_of_revision_limit(self) -> None:
        revised = review(decision="REVISE")
        client = replay(
            draft(1), revised, draft(2), revised, draft(3), revised, draft(4), review(),
            draft(5), review(preserves_story=True),
        )
        audit = StoryAudit()

        with patch("orchestrator.MAX_REVISIONS", 3):
            with self.assertRaisesRegex(WorkflowError, "eight-call"):
                await generate_story(example_data(), audit, client_factory=lambda: client)

        self.assertEqual(len(client.create_calls), 8)
        self.assertEqual(audit.termination_reason, "call_limit")
        client.close.assert_awaited_once()

    async def test_usage_marks_missing_counts_and_sums_only_reported_tokens(self) -> None:
        client = replay(
            completion(draft(1), (10, 3)), completion(review(), (0, 0)),
            completion(draft(4), (14, 0)), completion(review(preserves_story=True), (9, 6)),
        )
        audit = StoryAudit()

        await generate_story(example_data(), audit, client_factory=lambda: client)

        log = audit.as_dict()
        self.assertEqual(log["calls"][1]["input_tokens"], None)
        self.assertEqual(log["calls"][1]["output_tokens"], None)
        self.assertEqual(log["tokens"], {
            "reported_input_tokens": 33, "reported_output_tokens": 9,
            "reported_total_tokens": 42, "calls_with_usage": 3, "complete": False,
        })

    async def test_independent_requests_start_with_fresh_agent_contexts(self) -> None:
        clients = [replay(draft(1), review(), draft(4), review(preserves_story=True)) for _ in range(2)]
        for name, client in zip(("آراد", "نیلوفر"), clients):
            data = example_data()
            data["child"]["first_name"] = name
            await generate_story(data, StoryAudit(), client_factory=lambda: client)

            for call in client.create_calls[:3]:
                self.assertEqual(len(call["messages"]), 2)
            self.assertEqual(last_task(client, 0)["requirements"]["child"]["first_name"], name)
            client.close.assert_awaited_once()

    async def test_client_closes_when_agent_construction_fails(self) -> None:
        client = replay()

        with patch("orchestrator.create_agents", side_effect=RuntimeError("setup failed")):
            with self.assertRaisesRegex(RuntimeError, "setup failed"):
                await generate_story(example_data(), StoryAudit(), client_factory=lambda: client)

        client.close.assert_awaited_once()
