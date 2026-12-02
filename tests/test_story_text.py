import unittest

from story_text import count_story_words


class StoryWordCountTests(unittest.TestCase):
    def test_persian_words_keep_half_spaces_and_diacritics(self) -> None:
        self.assertEqual(count_story_words("می‌رَوَد\nخانهٔ\tاو\u00a0کتاب‌ها را،دید. ۱۲۳"), 7)

    def test_punctuation_without_spaces_separates_words(self) -> None:
        self.assertEqual(count_story_words("«آراد!»ربات🙂آمد"), 3)

    def test_symbols_and_isolated_combining_marks_are_not_words(self) -> None:
        self.assertEqual(count_story_words("\u0654، \u200c\u200d …🙂\n"), 0)
