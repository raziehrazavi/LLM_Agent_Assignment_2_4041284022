"""Strict JSON parsing and atomic UTF-8 JSON writes."""

import json
import os
import tempfile
from pathlib import Path


class JsonParseError(ValueError):
    """A JSON error safe to report without including any source text."""


def parse_json(text: str) -> object:
    def unique_object(pairs: list[tuple[str, object]]) -> dict[str, object]:
        result = dict(pairs)
        if len(result) != len(pairs):
            raise JsonParseError("Duplicate JSON keys are forbidden.")
        return result

    def reject_constant(_: str) -> None:
        raise JsonParseError("Non-finite values are forbidden in JSON.")

    try:
        return json.loads(text, object_pairs_hook=unique_object, parse_constant=reject_constant)
    except json.JSONDecodeError as error:
        raise JsonParseError(f"Invalid JSON syntax at line {error.lineno}, column {error.colno}.") from None
    except RecursionError:
        raise JsonParseError("JSON nesting is too deep.") from None
    except JsonParseError:
        raise
    except ValueError:
        raise JsonParseError("JSON contains an unsupported numeric value.") from None


def write_json(path: Path, data: object) -> None:
    """Replace the destination only after serialization succeeds."""
    with tempfile.NamedTemporaryFile(
        mode="w", encoding="utf-8", dir=path.parent, prefix=".json-", delete=False
    ) as temporary:
        temporary_path = Path(temporary.name)
        try:
            json.dump(data, temporary, ensure_ascii=False, indent=2, allow_nan=False)
            temporary.write("\n")
            temporary.close()
            os.replace(temporary_path, path)
        finally:
            temporary_path.unlink(missing_ok=True)
