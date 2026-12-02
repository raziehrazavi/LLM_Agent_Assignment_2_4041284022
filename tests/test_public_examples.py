import unittest
from pathlib import Path

from json_io import parse_json
from schemas import StoryInput

PUBLIC_CASES = Path(__file__).resolve().parents[1] / "examples" / "public"


class PublicExampleTests(unittest.TestCase):
    def test_all_ten_public_inputs_match_the_schema_and_case_targets(self) -> None:
        cases = (
            ("arad", "آراد", 7, 450),
            ("nika", "نیکا", 5, 225),
            ("tara", "تارا", 9, 550),
            ("sam", "سام", 6, 325),
            ("kian", "کیان", 8, 450),
            ("yalda", "یلدا", 7, 400),
            ("raha", "رها", 10, 550),
            ("amirali", "امیرعلی", 5, 225),
            ("mahsa", "مهسا", 8, 450),
            ("baran", "باران", 9, 500),
        )
        names = [f"{number:02}_{case[0]}.json" for number, case in enumerate(cases, start=1)]
        self.assertEqual(sorted(path.name for path in PUBLIC_CASES.glob("*.json")), names)
        for number, (filename, (_, first_name, age, word_count)) in enumerate(zip(names, cases), start=1):
            with self.subTest(case=filename):
                case = StoryInput.model_validate(parse_json((PUBLIC_CASES / filename).read_text(encoding="utf-8")))
                self.assertEqual(case.story_id, f"public_{number:02}")
                self.assertEqual((case.child.first_name, case.child.age), (first_name, age))
                self.assertEqual(case.story_request.target_word_count, word_count)
                self.assertTrue(case.story_request.must_include)

    def test_source_aligned_arad_uses_the_original_moral_and_exclusions(self) -> None:
        case = StoryInput.model_validate(parse_json((PUBLIC_CASES / "01_arad.json").read_text(encoding="utf-8")))

        self.assertEqual(case.story_request.moral, "کمک خواستن نشانه ضعف نیست")
        self.assertEqual(case.story_request.avoid, ["خشونت", "ترس شدید", "مرگ"])
        self.assertEqual(case.story_request.must_include, ["یک دایناسور کوچک", "ربات مهربان", "پایان امیدوارکننده"])
