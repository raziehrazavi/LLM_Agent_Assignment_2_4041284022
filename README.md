# Persian Children’s Story Generator

A university assignment that uses Microsoft AutoGen AgentChat to draft, review, revise, and polish personalized Persian children’s stories. A JSON request specifies the child’s age, interests, reading level, and the requested story elements. The CLI produces a validated Persian story for reading aloud.

- Three agents handle writing, rubric-based review, and narration.
- Each story allows up to two Author revisions and eight model calls, with no automatic retries.
- The CLI emits a five-field UTF-8 JSON output, a metadata-only audit, and an optional detailed trace for fictional cases.
- Offline tests use replay responses and verify the public inputs and final submission artifacts.

## Repository structure

```text
.
├── .env.example
├── .gitignore
├── README.md
├── report.md
├── requirements.txt
├── main.py
├── orchestrator.py
├── config.py
├── model_client.py
├── schemas.py
├── agent_response.py
├── json_io.py
├── story_text.py
├── story_audit.py
├── story_trace.py
├── test_connection.py
├── agents/
│   ├── __init__.py
│   ├── author.py
│   ├── editor.py
│   └── storyteller.py
├── prompts/
│   ├── author.txt
│   ├── editor.txt
│   └── storyteller.txt
├── examples/
│   ├── arad_input.json
│   ├── arad_output_v2.json
│   ├── arad_lite_optimized.json
│   ├── arad_sol_optimized.json
│   ├── public/
│   │   ├── 01_arad.json
│   │   ├── 02_nika.json
│   │   ├── 03_tara.json
│   │   ├── 04_sam.json
│   │   ├── 05_kian.json
│   │   ├── 06_yalda.json
│   │   ├── 07_raha.json
│   │   ├── 08_amirali.json
│   │   ├── 09_mahsa.json
│   │   └── 10_baran.json
│   └── submission/
│       ├── arad_sol_final_20261202.json
│       ├── nika_sol_final_20261202.json
│       └── tara_sol_final_20261202.json
├── logs/
│   ├── .gitkeep
│   ├── arad_trace_v2.json
│   ├── arad_lite_optimized_trace.json
│   ├── arad_sol_optimized_trace.json
│   ├── arad_sol_final_20261202_trace.json
│   ├── nika_sol_final_20261202_trace.json
│   └── tara_sol_final_20261202_trace.json
└── tests/
    ├── __init__.py
    ├── test_agents.py
    ├── test_cli.py
    ├── test_public_examples.py
    ├── test_schemas.py
    ├── test_story_text.py
    ├── test_submission_examples.py
    └── test_workflow.py
```

## Installation from a fresh checkout

The project was tested with **Python 3.15.2 on macOS ARM64**. Install Git and Python 3.15.2. In your terminal or Windows PowerShell, replace `REPOSITORY_URL` with the project’s clone URL and run the following commands. If you already have a checkout, open its root directory and start with the steps for your operating system.

```text
git clone "REPOSITORY_URL" story-generator
cd story-generator
```

### macOS and Linux

```sh
python3.15 -m venv .venv
source .venv/bin/activate
python --version
python -m pip install -r requirements.txt
```

Create the local configuration file from the template on a fresh checkout. Keep an existing `.env` if you already configured the checkout.

```sh
if [ ! -e .env ]; then
  (umask 077; cp .env.example .env)
fi
```

### Windows PowerShell

Create the environment with `py -3.15`. If `py` is unavailable, check that `python --version` reports Python 3.15.2 and use `python -m venv .venv` for the first command.

```powershell
py -3.15 -m venv .venv
.\.venv\Scripts\python.exe --version
.\.venv\Scripts\python.exe -m pip install -r requirements.txt

if (-not (Test-Path -LiteralPath .env)) {
    Copy-Item -LiteralPath .env.example -Destination .env
}
```

Activation is optional on Windows. To use the shorter `python` commands, you can activate the environment if your PowerShell execution policy permits it. If activation is blocked, use the direct `python.exe` commands shown for Windows.

```powershell
.\.venv\Scripts\Activate.ps1
```

Continue to [provider configuration](#provider-configuration) to fill in the local `.env` file.

## Agent roles

| Agent | Responsibility |
| --- | --- |
| Author | Writes an original, age-appropriate Persian story whose events reflect the child’s interests and requested moral, then revises it in response to feedback. |
| Editor | Checks the draft against the request and the assignment’s 100-point rubric. Returns a JSON decision, score, safety assessment, and actionable feedback. |
| Storyteller | Improves dialogue, cadence, warmth, and sensory detail for reading aloud while preserving the characters, events, moral, and ending. |

`orchestrator.generate_story()` validates the request, creates a shared OpenAI-compatible chat client and three fresh `AssistantAgent` contexts, and closes the client on success or failure. The Persian system prompts in `prompts/` specify the JSON contracts. The app validates plain or Markdown-fenced JSON locally, including exact keys, types, decisions, and score bounds. [AutoGen AgentChat documentation](https://microsoft.github.io/autogen/stable/user-guide/agentchat-user-guide/tutorial/agents.html)

## Workflow and fallbacks

The Author drafts and the Editor reviews. The Author can revise twice using the actual draft and latest feedback. The first approved draft is selected. If the revision limit is reached, the highest-scoring draft judged safe and usable is selected, with the earlier version winning ties. The audit identifies that selection as unapproved. The run fails if no safe, usable draft is available.

The Storyteller polishes the selected draft. Identical story text or whitespace-only changes trigger `narration_no_improvement` and the workflow returns the selected draft without another review. For changed text, the final Editor receives both versions and the original request in a fresh context, with no earlier scores or decisions. The Editor checks for meaningful read-aloud improvements as well as content preservation and safety. If narration or final review fails, or the Storyteller changes the moral field, the selected draft is used. The eight-call cap includes failed calls. No repair requests are sent for malformed replies.

The Editor prompt uses the nine scoring weights in §10 of the assignment. The workflow validates the candidate against the final output schema before providing evidence for the five technical points. The Editor’s score is an in-run assessment. The assignment grades program correctness and hidden cases separately.

## Provider configuration

The professor approved GapGPT for this project, as confirmed by the project owner. All recorded live runs used GapGPT. Set these values in the local `.env` file, replacing the example key with your own GapGPT API key.

```dotenv
LLM_API_KEY=your_api_key_here
LLM_BASE_URL=https://api.gapgpt.ir/v1
LLM_MODEL=gpt-6.2-sol
```

Keep the real key in `.env` or an exported environment variable. Git ignores `.env`. Exported values take precedence over the file. The OpenAI-compatible client can also be configured for an optional provider such as AvalAI using that provider’s own key, base URL, and model ID.

| Optional setting | Default | Allowed values |
| --- | --- | --- |
| `LLM_MAX_OUTPUT_TOKENS` | `4096` | Integer from `1` to `8192` per Author or Storyteller call |
| `LLM_TIMEOUT_SECONDS` | `60` | Integer from `1` to `120` per call |
| `LLM_MAX_RETRIES` | `0` | `0` only, so each attempted request counts once |

Each Editor review has a separate 1,200-token cap. The Editor prompt includes complete examples for draft and final reviews and requests one JSON object with concise feedback.

## Data contracts

`StoryInput` in `schemas.py` has three required fields.

| Field | Required values |
| --- | --- |
| `story_id` | A nonblank string. |
| `child` | `first_name`, `favorite_character`, and `reading_level` are nonblank strings. `age` is a nonnegative integer in years. `interests` is a list of nonblank strings. |
| `story_request` | `theme`, `moral`, and `setting` are nonblank strings. `target_word_count` is a positive integer. `must_include` and `avoid` are lists of nonblank strings. |

Lists may be empty. `reading_level` is free text so the input can describe a reading level in Persian. `StoryOutput` requires exactly five nonblank strings named `story_id`, `title`, `story`, `moral`, and `age_range`. The output uses the original story ID. The app derives `age_range` from the child’s age plus or minus one year, with a lower bound of zero, and uses the assignment’s ASCII form, such as `6-8`. Both schemas reject extra fields and incorrect types.

## CLI

The CLI sends live model requests. With `.venv` active, the same command works on macOS, Linux, and Windows PowerShell.

```sh
python main.py --input input.json --output output.json
```

For a public example, run the source-aligned Arad input. This sends live requests and writes a local `output.json`.

```sh
python main.py --input examples/public/01_arad.json --output output.json
```

In Windows PowerShell, you can also run the public example directly through the virtual environment.

```powershell
.\.venv\Scripts\python.exe main.py --input examples/public/01_arad.json --output output.json
```

[`examples/public/`](examples/public/) contains the ten inputs transcribed from the assignment. [`examples/arad_input.json`](examples/arad_input.json) is the archived input used for the comparative runs. [`examples/submission/`](examples/submission/) contains the three final generated outputs for source-aligned Arad, Nika, and Tara. The CLI writes validated UTF-8 JSON with readable Persian to the specified output path. A failure returns a nonzero status and preserves any preexisting output file. The output’s parent directory must exist.

| Final case | Public input | Generated output | Reviewed interaction trace |
| --- | --- | --- | --- |
| Arad | [Input](examples/public/01_arad.json) | [Output](examples/submission/arad_sol_final_20261202.json) | [Trace](logs/arad_sol_final_20261202_trace.json) |
| Nika | [Input](examples/public/02_nika.json) | [Output](examples/submission/nika_sol_final_20261202.json) | [Trace](logs/nika_sol_final_20261202_trace.json) |
| Tara | [Input](examples/public/03_tara.json) | [Output](examples/submission/tara_sol_final_20261202.json) | [Trace](logs/tara_sol_final_20261202_trace.json) |

The [Gemini revision trace](logs/arad_lite_optimized_trace.json) shows the Editor’s feedback and the Author’s resulting changes. The [final report](report.md) documents the evaluations and observed failure modes.

## Audit logs

Each CLI run writes a separate file under `logs/` with the configured `model_id`, interaction order, draft version metadata, review scores and issue categories, revision instruction counts, selection and fallback decisions, finish and termination reasons, and reported input and output token counts. Validation diagnostics distinguish invalid JSON syntax, missing fields, wrong types, invalid decisions, and truncation reported by the provider. Missing usage is `null` and partial story totals are marked incomplete. By default, full drafts and feedback stay in memory. Git allows the three reviewed fictional comparison traces and three reviewed submission traces by exact filename and ignores other run logs.

### Detailed trace for fictional cases

**Use `--trace` only with fictional child information.** The flag declares that the case is fictional. The CLI repeats this warning because complete agent replies can contain details from the input. When live evaluation is authorized, the public Arad case can be run with `.venv` active.

```sh
python main.py --input examples/public/01_arad.json --output output.json --trace logs/arad-trace.json
```

In Windows PowerShell without activation, use the same arguments with the virtual environment’s interpreter.

```powershell
.\.venv\Scripts\python.exe main.py --input examples/public/01_arad.json --output output.json --trace logs/arad-trace.json
```

The trace is a separate UTF-8 JSON file. The parent directory must exist. On macOS and Linux, the file is created with owner-only permissions. On Windows, keep local traces in a directory accessible only to your user account. The `calls` list contains numbered agent turns with validated drafts, revision instructions, scores, safety assessments, narration, the final review, reported token usage, finish reasons, and elapsed seconds per call. For a rejected reply, `validation_error` gives a safe diagnostic and `raw_reply` retains the redacted text when available, including on a failed run. `selected_draft` and `final_selection` point to their source call and give the selection reason. The top-level duration covers input processing through client cleanup and excludes file writes.

The trace includes the configured model identifier and excludes raw provider payloads, request headers, and original input. Credential-like text and known environment secret values echoed in replies are redacted before writing. Tracing uses the existing calls and leaves the default audit and the five-field story output separate.

## Troubleshooting

| Symptom | What to check |
| --- | --- |
| Authentication rejected | Check locally that the key is valid and belongs to the configured provider. Confirm the GapGPT `/v1` base URL and check for stale exported variables. |
| Model unavailable or access denied | Confirm that your GapGPT account has access to `gpt-6.2-sol` and that `LLM_MODEL` matches the provider’s model identifier. |
| Model-alias mismatch warning | In the final runs, GapGPT returned a dated `gpt-6.2-sol` identifier for the configured alias. If the run writes its output successfully, the warning needs no configuration change. |
| Request timeout | Check provider availability and connectivity, then review the audit for the affected call. Set `LLM_TIMEOUT_SECONDS` within `1`–`120` seconds if a different timeout is appropriate. Automatic retries are disabled. |
| Invalid or truncated response | Check `validation_error` and `finish_reason` in the local audit. The workflow uses an eligible safe fallback when available and otherwise returns an error. Use detailed traces only with fictional inputs. |
| Missing configuration | Check that `.env` exists next to `main.py` and that `LLM_API_KEY` and `LLM_MODEL` are set. Exported environment variables override the file. |

## Run offline

Run the commands for your operating system from the project directory. The tests use the virtual environment directly, so activation is optional.

### macOS and Linux

```sh
.venv/bin/python -B -m unittest discover -v
.venv/bin/python -B main.py --help
```

### Windows PowerShell

```powershell
.\.venv\Scripts\python.exe -B -m unittest discover -v
.\.venv\Scripts\python.exe -B main.py --help
```

The offline tests run the real agent orchestration using replay responses. They verify the call counts, fallbacks, response validation, usage accounting, context isolation, cleanup, and CLI file handling, including trace redaction. The file-mode assertions apply on POSIX systems, and the symlink test is skipped if Windows denies symlink creation privileges. `test_connection.py` remains the separate live Phase 1 connectivity check.
