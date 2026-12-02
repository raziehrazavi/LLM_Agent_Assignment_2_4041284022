import json
import unittest

from pydantic import ValidationError

from schemas import StoryInput, StoryOutput


def input_data() -> dict:
    return {
        "story_id": "test-001",
        "child": {
            "first_name": "نیلوفر",
            "age": 7,
            "interests": ["فرفره"],
            "favorite_character": "خرگوش",
            "reading_level": "ابتدایی",
        },
        "story_request": {
            "theme": "دوستی",
            "moral": "به دوستانمان کمک کنیم",
            "setting": "باغ",
            "target_word_count": 150,
            "must_include": ["درخت انار"],
            "avoid": [],
        },
    }


OUTPUT_FIELDS = {"story_id", "title", "story", "moral", "age_range"}
OUTPUT_PLACEHOLDERS = dict.fromkeys(OUTPUT_FIELDS, "آزمایشی")


class StoryInputTests(unittest.TestCase):
    def test_valid_nested_input_round_trips_through_json(self) -> None:
        data = input_data()
        story_input = StoryInput.model_validate_json(json.dumps(data))

        self.assertEqual(story_input.model_dump(), data)

    def test_rejects_invalid_numeric_fields(self) -> None:
        for section, field, value in (
            ("child", "age", -1),
            ("child", "age", "7"),
            ("story_request", "target_word_count", 0),
        ):
            with self.subTest(field=field, value=value):
                data = input_data()
                data[section][field] = value

                with self.assertRaises(ValidationError) as error:
                    StoryInput.model_validate(data)

                self.assertEqual(error.exception.errors()[0]["loc"], (section, field))

    def test_rejects_missing_child_field(self) -> None:
        data = input_data()
        del data["child"]["reading_level"]

        with self.assertRaises(ValidationError) as error:
            StoryInput.model_validate(data)

        self.assertEqual(error.exception.errors()[0]["loc"], ("child", "reading_level"))

    def test_rejects_unexpected_nested_field(self) -> None:
        data = input_data()
        data["child"]["extra"] = "unexpected"

        with self.assertRaises(ValidationError) as error:
            StoryInput.model_validate(data)

        self.assertEqual(error.exception.errors()[0]["type"], "extra_forbidden")

    def test_rejects_blank_list_item(self) -> None:
        data = input_data()
        data["story_request"]["avoid"] = ["  "]

        with self.assertRaises(ValidationError) as error:
            StoryInput.model_validate(data)

        self.assertEqual(error.exception.errors()[0]["loc"], ("story_request", "avoid", 0))


class StoryOutputTests(unittest.TestCase):
    def test_serializes_exactly_the_five_required_fields(self) -> None:
        output = StoryOutput.model_validate(OUTPUT_PLACEHOLDERS)

        self.assertEqual(set(json.loads(output.model_dump_json())), OUTPUT_FIELDS)

    def test_rejects_extra_output_field(self) -> None:
        with self.assertRaises(ValidationError) as error:
            StoryOutput.model_validate({**OUTPUT_PLACEHOLDERS, "feedback": "آزمایشی"})

        self.assertEqual(error.exception.errors()[0]["type"], "extra_forbidden")

    def test_rejects_blank_and_missing_output_fields(self) -> None:
        for field in OUTPUT_FIELDS:
            with self.subTest(field=field):
                with self.assertRaises(ValidationError):
                    StoryOutput.model_validate({**OUTPUT_PLACEHOLDERS, field: "   "})
                missing_field = OUTPUT_PLACEHOLDERS.copy()
                del missing_field[field]
                with self.assertRaises(ValidationError):
                    StoryOutput.model_validate(missing_field)
