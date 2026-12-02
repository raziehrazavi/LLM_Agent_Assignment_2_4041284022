"""Validate agent replies and report errors without echoing model text."""

import re

from autogen_core.models import FinishReasons
from pydantic import BaseModel, ValidationError

from json_io import JsonParseError, parse_json

JSON_FENCE = re.compile(
    r"(?P<fence>`{3,}|~{3,})[ \t]*(?:json)?[ \t]*\r?\n(?P<body>.*?)\r?\n[ \t]*(?P=fence)",
    re.IGNORECASE | re.DOTALL,
)


class ResponseValidationError(ValueError):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


def _schema_problem(error: ValidationError, parsed: object) -> ResponseValidationError:
    expected_types = {
        "bool_type": "boolean", "int_type": "integer", "list_type": "array",
        "model_type": "object", "string_type": "string",
    }
    issues = error.errors(include_input=False, include_context=False, include_url=False)
    problems = []
    codes = set()
    for issue in issues[:5]:
        location = issue["loc"]
        kind = issue["type"]
        if kind == "extra_forbidden":
            # The name of an unexpected key is arbitrary model text.
            location = (*location[:-1], "<unexpected key>")
        path = ".".join(map(str, location)) or "response"

        if kind == "missing":
            code, problem = "missing_fields", f"missing required field {path}"
        elif kind in expected_types:
            code, problem = "incorrect_field_type", f"incorrect field type at {path} (expected {expected_types[kind]})"
        elif kind == "literal_error" and location == ("decision",):
            if isinstance(parsed, dict) and not isinstance(parsed.get("decision"), str):
                code, problem = "incorrect_field_type", "incorrect field type at decision (expected string)"
            else:
                code, problem = "invalid_decision", "invalid decision (expected APPROVE or REVISE)"
        elif kind == "extra_forbidden":
            code, problem = "unexpected_fields", f"unexpected field at {path}"
        elif kind in {"greater_than_equal", "less_than_equal"} and path == "score":
            code, problem = "invalid_score", "score must be from 0 to 100"
        elif kind == "value_error" and not location:
            code, problem = "inconsistent_review", "review violates approval, usability, or revision requirements"
        else:
            code, problem = "invalid_field_value", f"invalid value at {path}"
        codes.add(code)
        problems.append(problem)

    if len(issues) > len(problems):
        problems.append(f"{len(issues) - len(problems)} more validation errors")
    code = next(iter(codes)) if len(codes) == 1 else "invalid_schema"
    message = ". ".join(problem[0].upper() + problem[1:] for problem in problems)
    return ResponseValidationError(code, message + ".")


def validate_response[Reply: BaseModel](
    text: str | None, schema: type[Reply], finish_reason: FinishReasons | None
) -> Reply:
    if finish_reason == "length":
        raise ResponseValidationError("truncated_response", "Response was truncated (finish reason `length`).")
    if finish_reason == "content_filter":
        raise ResponseValidationError("content_filtered", "The provider stopped generation with its content filter.")
    if text is None:
        raise ResponseValidationError("missing_text", "Expected a text reply from the assigned agent.")

    content = text.strip()
    fence = JSON_FENCE.fullmatch(content)
    try:
        parsed = parse_json(fence["body"] if fence else content)
    except JsonParseError as error:
        raise ResponseValidationError("invalid_json", str(error)) from None

    try:
        return schema.model_validate(parsed)
    except ValidationError as error:
        raise _schema_problem(error, parsed) from None
