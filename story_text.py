"""Deterministic text measurements for story reviews and audits."""

from unicodedata import category


def count_story_words(text: str) -> int:
    """Count letter and digit runs, keeping Persian half-spaces and marks within words."""
    count = 0
    in_word = False
    for character in text:
        if character.isalnum():
            if not in_word:
                count += 1
            in_word = True
        elif character not in "\u200c\u200d" and not category(character).startswith("M"):
            in_word = False
    return count
