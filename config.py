"""Load settings for an OpenAI-compatible provider."""

import os
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlsplit

from dotenv import load_dotenv

DEFAULT_BASE_URL = "https://api.gapgpt.ir/v1"
ENV_FILE = Path(__file__).resolve().with_name(".env")


@dataclass(frozen=True)
class LLMConfig:
    api_key: str = field(repr=False)
    base_url: str
    model: str


def load_config() -> LLMConfig:
    """Load the local .env while preserving exported environment variables."""
    load_dotenv(ENV_FILE, override=False, interpolate=False)

    api_key = os.environ.get("LLM_API_KEY", "").strip()
    model = os.environ.get("LLM_MODEL", "").strip()
    base_url = os.environ.get("LLM_BASE_URL", "").strip() or DEFAULT_BASE_URL

    required = {"LLM_API_KEY": api_key, "LLM_MODEL": model}
    missing = [name for name, value in required.items() if not value]
    if missing:
        raise ValueError(f"Set {', '.join(missing)} in .env or the environment.")

    url_error = (
        "LLM_BASE_URL must be an absolute HTTP(S) URL "
        "without credentials, a query, or a fragment."
    )
    try:
        parts = urlsplit(base_url)
        port = parts.port
    except ValueError:
        raise ValueError(url_error) from None

    if (
        parts.scheme not in {"http", "https"}
        or not parts.hostname
        or parts.username is not None
        or "?" in base_url
        or "#" in base_url
        or port == 0
        or any(character.isspace() for character in base_url)
    ):
        raise ValueError(url_error)

    return LLMConfig(api_key=api_key, base_url=base_url, model=model)
