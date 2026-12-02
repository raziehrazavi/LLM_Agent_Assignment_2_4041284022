"""Agent factories and their shared prompt loader."""

from pathlib import Path

PROMPTS_DIR = Path(__file__).resolve().parents[1] / "prompts"


def load_prompt(filename: str) -> str:
    """Read a required UTF-8 system prompt from the project prompt directory."""
    prompt = (PROMPTS_DIR / filename).read_text(encoding="utf-8").strip()
    if not prompt:
        raise ValueError(f"System prompt is empty: {filename}")
    return prompt
