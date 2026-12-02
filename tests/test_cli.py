import io
import json
import os
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from functools import partial
from pathlib import Path
from unittest.mock import patch

from main import main
from orchestrator import generate_story
from tests.test_workflow import EXAMPLE, FINAL_FIELDS, completion, draft, replay, review


class CLITests(unittest.TestCase):
    def assert_owner_only_mode_on_posix(self, path: Path) -> None:
        if os.name == "posix":
            self.assertEqual(path.stat().st_mode & 0o777, 0o600)

    def run_cli(self, directory, source, destination, client=None, *, trace=None) -> tuple[int, str, str]:
        out, err = io.StringIO(), io.StringIO()
        workflow = partial(generate_story, client_factory=lambda: client)
        with (
            patch("main.LOG_DIR", directory / "logs"),
            patch("main.generate_story", side_effect=workflow) as generate,
            redirect_stdout(out),
            redirect_stderr(err),
        ):
            args = ["--input", str(source), "--output", str(destination)]
            if trace is not None:
                args.extend(["--trace", str(trace)])
            code = main(args)
            if client is None:
                generate.assert_not_called()
        return code, out.getvalue(), err.getvalue()

    def test_cli_writes_readable_persian_and_keeps_sensitive_text_out_of_logs(self) -> None:
        private_draft = {**draft(1), "story": "متن آزمایشی برای آراد"}
        client = replay(private_draft, review(), draft(4), review(preserves_story=True))
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            output = root / "output.json"

            code, stdout, stderr = self.run_cli(root, EXAMPLE, output, client)

            self.assertEqual((code, stderr), (0, ""))
            self.assertIn("Story written", stdout)
            text = output.read_text(encoding="utf-8")
            self.assertEqual(set(json.loads(text)), FINAL_FIELDS)
            self.assertIn("عنوان آزمایشی", text)
            self.assert_owner_only_mode_on_posix(output)

            log_path, = (root / "logs").glob("*.json")
            log_text = log_path.read_text(encoding="utf-8")
            self.assertNotIn("آراد", log_text)
            self.assertNotIn("public-example-01", log_text)
            self.assertNotIn("متن آزمایشی", log_text)
            self.assert_owner_only_mode_on_posix(log_path)
            log = json.loads(log_text)
            self.assertEqual(log["termination_reason"], "completed")
            self.assertEqual(log["tokens"]["reported_total_tokens"], 72)
            self.assertTrue(log["tokens"]["complete"])

    def test_invalid_input_json_does_not_replace_previous_output(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source, output = root / "input.json", root / "output.json"
            source.write_text('{"story_id": "one", "story_id": "two"}', encoding="utf-8")
            output.write_text("prior file", encoding="utf-8")

            code, stdout, stderr = self.run_cli(root, source, output)

            self.assertEqual((code, stdout), (1, ""))
            self.assertIn("Duplicate JSON keys", stderr)
            self.assertEqual(output.read_text(encoding="utf-8"), "prior file")

    def test_malformed_model_reply_does_not_create_output(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            output = root / "output.json"
            client = replay("bad JSON")

            code, stdout, stderr = self.run_cli(root, EXAMPLE, output, client)

            self.assertEqual((code, stdout), (1, ""))
            self.assertIn("Author returned invalid", stderr)
            self.assertFalse(output.exists())
            client.close.assert_awaited_once()

    def test_output_write_failure_returns_nonzero_and_logs_reason(self) -> None:
        client = replay(draft(1), review(), draft(4), review(preserves_story=True))
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            output = root / "missing-directory" / "output.json"

            code, stdout, stderr = self.run_cli(root, EXAMPLE, output, client)

            self.assertEqual((code, stdout), (1, ""))
            self.assertIn("Could not write the final story JSON", stderr)
            self.assertFalse(output.exists())
            log_path, = (root / "logs").glob("*.json")
            self.assertEqual(json.loads(log_path.read_text())["termination_reason"], "output_write_failed")

    def test_trace_contains_revision_narration_and_final_fallback(self) -> None:
        feedback = review(decision="REVISE", score=72)
        final_review = review(decision="REVISE", preserves_story=False)
        responses = [draft(1), feedback, draft(2), review(), draft(4), final_review]
        client = replay(*responses[:-1], completion(final_review, (0, 0)))
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            output, trace_path = root / "output.json", root / "trace.json"

            code, _, stderr = self.run_cli(root, EXAMPLE, output, client, trace=trace_path)

            self.assertEqual(code, 0)
            self.assertIn("Use only fictional child information", stderr)
            trace = json.loads(trace_path.read_text(encoding="utf-8"))
            self.assert_owner_only_mode_on_posix(trace_path)
            self.assertEqual(len(client.create_calls), 6)
            self.assertEqual([call["number"] for call in trace["calls"]], list(range(1, 7)))
            self.assertEqual([call["agent"] for call in trace["calls"]],
                             ["Author", "Editor", "Author", "Editor", "Storyteller", "Editor"])
            self.assertEqual([call["response"] for call in trace["calls"]], responses)
            self.assertTrue(all(call["elapsed_seconds"] >= 0 for call in trace["calls"]))
            self.assertGreaterEqual(trace["elapsed_seconds"], sum(call["elapsed_seconds"] for call in trace["calls"]))
            self.assertEqual(trace["calls"][0]["input_tokens"], 11)
            self.assertEqual(trace["calls"][0]["output_tokens"], 7)
            self.assertIsNone(trace["calls"][-1]["input_tokens"])
            self.assertEqual(trace["tokens"]["reported_total_tokens"], 90)
            self.assertFalse(trace["tokens"]["complete"])
            self.assertEqual(trace["selected_draft"], {
                "version": 2, "call": 3, "approved": True, "reason": "editor_approval",
            })
            self.assertEqual(trace["final_selection"], {
                "source": "Author", "call": 3, "reason": "final_review_rejected",
            })
            story = json.loads(output.read_text(encoding="utf-8"))
            self.assertEqual(set(story), FINAL_FIELDS)
            self.assertEqual(story["story"], draft(2)["story"])
            audit_path, = (root / "logs").glob("*.json")
            audit = json.loads(audit_path.read_text(encoding="utf-8"))
            self.assertNotIn("elapsed_seconds", audit)
            self.assertTrue(all("response" not in call for call in audit["calls"]))
            self.assertNotIn(feedback["revision_instructions"][0], audit_path.read_text(encoding="utf-8"))

    def test_trace_keeps_unapproved_selection_and_eight_call_budget(self) -> None:
        client = replay(
            draft(1), review(decision="REVISE", score=85),
            draft(2), review(decision="REVISE", score=92, safe=False, usable=False),
            draft(3), review(decision="REVISE", score=70),
            draft(4), review(preserves_story=True),
        )
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            trace_path = root / "trace.json"

            code, _, _ = self.run_cli(root, EXAMPLE, root / "output.json", client, trace=trace_path)

            self.assertEqual(code, 0)
            self.assertEqual(len(client.create_calls), 8)
            trace = json.loads(trace_path.read_text(encoding="utf-8"))
            self.assertEqual(trace["selected_draft"], {
                "version": 1, "call": 1, "approved": False, "reason": "revision_limit_reached",
            })
            self.assertEqual(trace["final_selection"], {
                "source": "Storyteller", "call": 7, "reason": "final_review_approved",
            })

    def test_trace_redacts_echoed_credentials_and_keeps_validated_feedback(self) -> None:
        fake_key = "fake-test-key-for-tracing"
        fake_secret = "fake-environment-secret-for-tracing"
        fake_header = "fake-header-value-for-tracing"
        feedback = review(decision="REVISE")
        feedback["revision_instructions"] = [f"پیشنهاد آزمایشی {fake_secret}"]
        first_draft = {**draft(1), "story": f"متن آزمایشی {fake_key}\nAuthorization: Bearer {fake_header}"}
        client = replay(first_draft, feedback, draft(2), review(), draft(4), review(preserves_story=True))
        with (
            tempfile.TemporaryDirectory() as directory,
            patch.dict(os.environ, {"LLM_API_KEY": fake_key, "TEST_PASSWORD": fake_secret}),
        ):
            root = Path(directory)
            trace_path = root / "trace.json"

            code, stdout, stderr = self.run_cli(root, EXAMPLE, root / "output.json", client, trace=trace_path)

            self.assertEqual(code, 0)
            content = trace_path.read_text(encoding="utf-8")
            for sensitive in (fake_key, fake_secret, fake_header, "Authorization:", "LLM_API_KEY"):
                self.assertNotIn(sensitive, content + stdout + stderr)
            self.assertIn("متن آزمایشی [REDACTED]", content)
            self.assertIn("پیشنهاد آزمایشی [REDACTED]", content)

    def test_failed_run_traces_redacted_raw_reply_and_validation_diagnostics(self) -> None:
        fake_secret = "fake-test-key-داستان"
        fake_header = "private-test-auth-header"
        escaped_secret = json.dumps(fake_secret, ensure_ascii=True)[1:-1]
        malformed = f'{{"decision":"APPROVE","note":"{escaped_secret}",\nAuthorization: Basic {fake_header}'
        client = replay(draft(1), completion(malformed, finish_reason="length"))
        with tempfile.TemporaryDirectory() as directory, patch.dict(os.environ, {"LLM_API_KEY": fake_secret}):
            root = Path(directory)
            output, trace_path = root / "output.json", root / "trace.json"

            code, _, stderr = self.run_cli(root, EXAMPLE, output, client, trace=trace_path)

            self.assertEqual(code, 1)
            self.assertFalse(output.exists())
            self.assertIn("Response was truncated", stderr)
            trace = json.loads(trace_path.read_text(encoding="utf-8"))
            self.assertEqual(trace["termination_reason"], "truncated_response")
            self.assertEqual(trace["calls"][0]["response"], draft(1))
            failed = trace["calls"][1]
            self.assertIsNone(failed["response"])
            self.assertEqual(failed["finish_reason"], "length")
            self.assertEqual(failed["validation_error"]["code"], "truncated_response")
            self.assertIn('"note":"[REDACTED]"', failed["raw_reply"])
            for sensitive in (fake_secret, escaped_secret, fake_header, "Authorization:"):
                self.assertNotIn(sensitive, failed["raw_reply"] + stderr)
            self.assertIsNone(trace["final_selection"])
            audit_path, = (root / "logs").glob("*.json")
            audit = json.loads(audit_path.read_text(encoding="utf-8"))
            self.assertNotIn("raw_reply", audit["calls"][1])
            self.assertEqual(audit["calls"][1]["validation_error"], failed["validation_error"])

    def test_trace_cannot_overwrite_output_through_a_symlink(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            output, trace_path = root / "output.json", root / "trace.json"
            output.write_text("prior file", encoding="utf-8")
            try:
                trace_path.symlink_to(output)
            except OSError as error:
                if os.name == "nt" and getattr(error, "winerror", None) == 1314:
                    self.skipTest("The Windows account lacks permission to create symlinks.")
                raise

            code, _, stderr = self.run_cli(root, EXAMPLE, output, trace=trace_path)

            self.assertEqual(code, 1)
            self.assertIn("separate trace file", stderr)
            self.assertEqual(output.read_text(encoding="utf-8"), "prior file")
