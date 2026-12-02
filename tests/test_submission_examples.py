import json
import unittest
from pathlib import Path

from schemas import StoryInput, StoryOutput
from story_text import count_story_words

ROOT = Path(__file__).resolve().parents[1]


class SubmissionExampleTests(unittest.TestCase):
    def test_final_story_lengths_match_page_six_and_the_selected_trace_drafts(self) -> None:
        cases = (
            ("01", "arad", 450, 400, 500, 411, 2060),
            ("02", "nika", 225, 200, 250, 227, 1089),
            ("03", "tara", 550, 500, 600, 520, 2680),
        )
        for number, name, target, minimum, maximum, expected, characters in cases:
            with self.subTest(case=name):
                stem = f"{name}_sol_final_20261202"
                source_path = ROOT / "examples" / "public" / f"{number}_{name}.json"
                output_path = ROOT / "examples" / "submission" / f"{stem}.json"
                trace_path = ROOT / "logs" / f"{stem}_trace.json"
                source = StoryInput.model_validate_json(source_path.read_bytes())
                output_json = json.loads(output_path.read_text(encoding="utf-8"))
                output = StoryOutput.model_validate(output_json)
                trace = json.loads(trace_path.read_text(encoding="utf-8"))

                self.assertEqual(output.story_id, source.story_id)
                self.assertEqual(output.moral, source.story_request.moral)
                age = source.child.age
                self.assertEqual(output.age_range, f"{max(0, age - 1)}-{age + 1}")
                self.assertEqual(source.story_request.target_word_count, target)

                story = output_json["story"]
                whitespace_count = len(story.split())
                self.assertEqual(whitespace_count, expected)
                self.assertEqual(count_story_words(story), whitespace_count)
                self.assertEqual(len(story), characters)
                self.assertLessEqual(minimum, whitespace_count)
                self.assertLessEqual(whitespace_count, maximum)

                final_call_number = trace["final_selection"]["call"]
                final_call, = (call for call in trace["calls"] if call["number"] == final_call_number)
                final_event, = (event for event in trace["events"]
                                if event["event"] == "draft" and event["after_call"] == final_call_number)
                self.assertEqual(final_call["response"]["story"], story)
                self.assertEqual(final_event["word_count"], whitespace_count)
