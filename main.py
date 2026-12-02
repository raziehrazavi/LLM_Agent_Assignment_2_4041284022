"""Command-line entry point for the Persian children's story project."""

import argparse
import asyncio
import logging
import sys
from pathlib import Path
from time import perf_counter
from uuid import uuid4

from autogen_core import EVENT_LOGGER_NAME, TRACE_LOGGER_NAME

from config import ENV_FILE
from json_io import parse_json, write_json
from orchestrator import WorkflowError, generate_story
from story_audit import StoryAudit
from story_trace import StoryTrace

LOG_DIR = Path(__file__).resolve().with_name("logs")
TRACE_WARNING = "Detailed traces contain full agent replies. Use only fictional child information."


def _read_input(input_path: Path, output_path: Path) -> object:
    try:
        if output_path.resolve() in {input_path.resolve(), ENV_FILE.resolve()}:
            raise WorkflowError("invalid_paths", "Use a separate output file from the input and .env.")
        content = input_path.read_text(encoding="utf-8")
    except UnicodeError:
        raise WorkflowError("invalid_input_encoding", "The input file must use UTF-8.") from None
    except OSError:
        raise WorkflowError("input_read_failed", "Could not read the input JSON file.") from None

    try:
        return parse_json(content)
    except ValueError as error:
        raise WorkflowError("invalid_input_json", f"Invalid input JSON. {error}") from None


def _check_trace_path(trace_path: Path, *reserved_paths: Path) -> None:
    if trace_path.resolve() in {path.resolve() for path in reserved_paths}:
        raise WorkflowError("invalid_trace_path", "Use a separate trace file from the input, output, audit, and .env.")
    if trace_path.is_dir() or not trace_path.parent.is_dir():
        raise WorkflowError("invalid_trace_path", "The trace must be a file path with an existing parent directory.")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Persian children's story generator")
    parser.add_argument("--input", required=True, type=Path, help="UTF-8 story request JSON")
    parser.add_argument("--output", required=True, type=Path, help="Destination for the final story JSON")
    parser.add_argument("--trace", type=Path, metavar="PATH", help=f"Write a detailed JSON trace. {TRACE_WARNING}")
    args = parser.parse_args(argv)

    audit = StoryAudit()
    log_path = LOG_DIR / f"story-{uuid4().hex}.json"
    result = None
    started = perf_counter()
    try:
        if args.trace is not None:
            _check_trace_path(args.trace, args.input, args.output, log_path, ENV_FILE)
            print(TRACE_WARNING, file=sys.stderr)
            audit = StoryTrace()
        data = _read_input(args.input, args.output)
        result = asyncio.run(generate_story(data, audit))
    except WorkflowError as error:
        audit.termination_reason = error.reason
        print(error, file=sys.stderr)
    except Exception:
        # SDK errors can contain headers or request data. Only show controlled messages.
        audit.termination_reason = "unexpected_error"
        print("Story generation failed while preparing or running the agents.", file=sys.stderr)

    trace = None
    if isinstance(audit, StoryTrace):
        try:
            trace = audit.trace_dict(perf_counter() - started, result.storyteller_used if result is not None else None)
            write_json(args.trace, trace)
        except (OSError, ValueError):
            audit.termination_reason = "trace_write_failed"
            result = None
            print("Could not write the detailed trace JSON.", file=sys.stderr)

    try:
        LOG_DIR.mkdir(parents=True, exist_ok=True, mode=0o700)
        write_json(log_path, audit.as_dict())
    except OSError:
        print("Could not write the workflow audit log.", file=sys.stderr)
        return 1

    if result is None:
        return 1

    try:
        write_json(args.output, result.output.model_dump())
    except (OSError, ValueError):
        print("Could not write the final story JSON.", file=sys.stderr)
        audit.termination_reason = "output_write_failed"
        try:
            write_json(log_path, audit.as_dict())
        except OSError:
            print("Could not update the workflow audit log.", file=sys.stderr)
        if trace is not None:
            trace["termination_reason"] = audit.termination_reason
            try:
                write_json(args.trace, trace)
            except (OSError, ValueError):
                print("Could not update the detailed trace JSON.", file=sys.stderr)
        return 1

    if result.selected.review.decision != "APPROVE":
        print("The selected draft was assessed as safe and usable without draft approval.", file=sys.stderr)
    if not result.storyteller_used:
        print("Used the previously evaluated draft as the final story.", file=sys.stderr)
    print(f"Story written. Workflow audit saved as {log_path.name}.")
    return 0


if __name__ == "__main__":
    # AutoGen event records can include raw prompts and completions.
    for logger_name in (EVENT_LOGGER_NAME, TRACE_LOGGER_NAME):
        logging.getLogger(logger_name).disabled = True
    raise SystemExit(main())
