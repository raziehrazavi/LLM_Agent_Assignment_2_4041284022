# Final Project Report — Personalized Persian Children's Story Generation Using Multi-Agent LLMs

## Project status

The project generates personalized Persian children’s stories with Microsoft AutoGen AgentChat. It progressed from a GapGPT connection test, which the project owner reported returned Persian text and used 60 tokens, to three independent agents, validated schemas, and a complete draft–review–narration workflow. The final submission includes three generated stories and reviewed interaction traces. The professor approved GapGPT for this project, as confirmed by the project owner.

## Implementation

- The Persian prompts define the Author’s draft and revision behavior, the Editor’s scoring and safety review, and the Storyteller’s read-aloud polish. Each agent treats the user’s requirements and any story text as data.
- The orchestrator validates each JSON reply, including fenced replies. It retains every evaluated draft and score in memory. It selects the first approved draft or the highest-scoring safe, usable draft after two revisions. An unapproved selection is recorded explicitly. If no such draft exists, the workflow terminates with a controlled error.
- The final Editor compares the Storyteller’s text with the selected draft. A failed final review, failed or malformed narration, or changed moral field falls back to the selected draft. The call budget is checked before every agent turn. The text-only agents make one completion per turn and automatic retries are disabled.
- The CLI reads UTF-8 JSON and publishes the five-field final output atomically. Default audit files identify the version and word count for each draft and record the decision, safety verdict, issue categories, and revision instruction count for each review. Token totals sum reported usage and identify incomplete coverage.
- `examples/arad_input.json` preserves the fictional request used for the three archived Arad runs. `examples/public/` contains the source-aligned public input set.

```mermaid
flowchart TD
    Input[Validate input] --> Author[Author drafts or revises]
    Author --> Editor[Editor reviews draft]
    Editor -->|Revision requested and budget remains| Author
    Editor -->|Approved or best safe usable draft at limit| Selected[Select draft]
    Editor -->|No safe usable draft| Error[Return controlled error]
    Selected --> Narrate[Storyteller rewrites for oral narration]
    Narrate -->|Changed text| Final[Editor reviews in fresh context]
    Narrate -->|Unchanged text or failure| Fallback[Use selected Author draft]
    Final -->|Approved and moral preserved| Output[Validate and write JSON]
    Final -->|Rejected, invalid, or moral changed| Fallback
    Fallback --> Output
```

## Interaction trace for fictional cases

`--trace PATH` is an explicit opt-in for fictional child information. It exports the chronological validated replies, including complete Editor feedback, scores, revisions, Storyteller narration, and the final review. Selection fields reference the originating calls and record the reason, including fallback. The trace reports elapsed time and reported token usage per call and per run. It excludes raw requests and credentials, and redacts known secret values and credential-like text echoed in replies. The default audit remains metadata-only. The two-revision and eight-call limits apply with tracing enabled.

## Offline verification

Verification used the existing Python 3.15.2 `.venv` on macOS ARM64. All 60 offline tests passed, including schema checks for all ten public input files and independent word-count and trace comparisons for the three final outputs. Syntax and imports passed for the project Python modules, and `pip check` reported no broken requirements. The CLI help showed the required input and output arguments and the fictional-only trace warning.

Replay tests exercised four calls for immediate approval, six for one revision, and eight for two revisions. A separate test attempted to extend the workflow past eight calls and verified that the ninth request was blocked. Other tests covered malformed replies, unsafe or unusable drafts, fallback selection, final narration rejection, exact UTF-8 output, private audit files, token usage, and client cleanup.

Trace tests checked complete revision and narration records, the eight-call unapproved selection path, fallback identification, secret redaction, partial failure traces, and path separation. Temporary replay traces served as test assertions. All archived live files were preserved.

## First live evaluation and follow-up

The first live run accepted the initial Editor review, which returned `REVISE` with a score of 85 and marked the draft safe but unusable. The Author’s revision passed schema validation. The second Editor reply failed validation on call four after 90 reported output tokens. The saved audit and trace lack its text, the individual validation error, and its finish reason. That leaves the precise rejection cause and truncation status unresolved. The initial draft was ineligible for fallback.

The Editor prompt now includes a complete JSON template for each review stage. The Editor has a 1,200-token cap and concise feedback instructions. Review validation surfaces syntax, field, decision, and consistency errors while preserving the existing safety gates. Completion finish reasons are captured before AgentChat discards them. The fictional-only trace retains redacted text for rejected replies, while the default audit contains diagnostic metadata. Offline regressions cover a short invalid second review, reported truncation, the Editor token cap at the SDK boundary, and the existing fallback paths.

## First successful live run

The first successful live run used four calls, 7,255 input tokens, and 1,728 output tokens. It returned 418 Persian words in 14.32 seconds. The Author’s draft scored 95. The Storyteller returned the same title, story, and moral, and the final review scored it 100. The archived output and logs preserve this result.

The final review considers oral quality in a fresh context. Identical or whitespace-only narration produces a `narration_no_improvement` event and returns the selected draft without a final call. The audit and trace record the configured model identifier.

## Final prompt refinements

- The Author uses four flexible age bands and the child’s reading level to choose vocabulary, sentence structure, and plot complexity. An internal plan connects motivation, conflict, causal progression, climax, and resolution to the requested moral. The response stays within the existing JSON contract. Personalization affects what the child does, and the moral emerges from decisions and consequences.
- The Editor applies the nine rubric weights from `LLMAgents_E2.pdf`, §10, page 8. Five calibration bands apply separately to each criterion. The prompt separates score from approval, prioritizes evidence-based feedback, and uses two Persian examples of a concrete issue and a feasible revision. The five-point program-and-output criterion uses the workflow’s candidate schema check as in-run evidence.
- The Storyteller uses two short before-and-after examples from different settings to demonstrate pacing, natural dialogue, and sensory description within the same plot. The prompt asks for meaningful oral improvements at the child’s level and preserves the selected draft’s exact moral and causal sequence.
- If the requested moral is unsafe, the Author selects a safe, age-appropriate alternative. The Editor evaluates that adaptation on its merits and rejects text that repeats or promotes the unsafe moral. The Storyteller preserves the selected draft’s moral, and the workflow uses the existing exact-match fallback if narration alters it.

For each Editor review, Python supplies `actual_word_count` and `target_word_count` in `workflow_metadata`, separate from the user’s requirements. The audit uses the same counter. It counts contiguous runs of Unicode letters and digits, with spaces and punctuation acting as boundaries. Persian half-spaces, zero-width joiners, and combining marks do not break a word. For example, `می‌رَوَد` counts as one and `آراد،ربات` counts as two. The count is advisory, with no fixed tolerance for acceptance.

| Persian prompt | Whitespace-delimited words | UTF-8 bytes |
| --- | ---: | ---: |
| Author | 529 | 4,810 |
| Editor | 1,111 | 10,354 |
| Storyteller | 411 | 3,890 |

## Comparative Arad evaluation

The table separates trace measurements, internal Editor scores in chronological order, and the supplied independent subjective scores. A’s model identification comes from the evaluator because its trace predates `model_id` logging. The associated output for each experiment matches the trace’s final selection.

| Run | Model and prompts | Calls / Author revisions | Input / output / total tokens | Elapsed | Narration | Internal Editor scores | Independent subjective score |
| --- | --- | ---: | ---: | ---: | --- | --- | ---: |
| A | Gemini 3.1 Flash-Lite, old | 4 / 0 | 7,255 / 1,728 / 8,983 | 14.32 s | Returned the Author draft verbatim | 95, 100 | 82/100 |
| B | Gemini 3.1 Flash-Lite, optimized | 6 / 1 | 16,776 / 2,988 / 19,764 | 25.99 s | Meaningful changes, with a lost causal detail | 82, 98, 98 | 83/100 |
| C | GPT-6.2 Sol, optimized | 4 / 0 | 10,082 / 2,214 / 12,296 | 28.69 s | Meaningful narration improvements | 96, 96 | 93/100 |

### Estimated cost

As of 2026-12-02, the model makers’ published uncached standard text rates were $0.25 input and $1.50 output per million tokens for Gemini, and $2.00 input and $10.00 output for GPT-6.2 Sol. Applying `input_tokens × input_rate / 1,000,000 + output_tokens × output_rate / 1,000,000` to the reported counts gives these reference estimates. Actual GapGPT charges were unavailable. Provider rates, caching, fees, and billing adjustments may differ. [Google Gemini API pricing](https://aistudio.google.com/docs/pricing#gemini-3.1-flash-lite), [OpenAI documentation for GPT-6.2 Sol](https://developers.openai.com/api/docs/models/gpt-6.2-sol#pricing)

| Run | Estimated USD at published direct API rates |
| --- | ---: |
| A | $0.00441 |
| B | $0.00868 |
| C | $0.04230 |

GPT-6.2 Sol is the provisional preferred model for the next cases. C earned the highest independent score and used fewer calls and tokens than B, though it took longer and had a higher estimated reference cost. One run per configuration on a single input cannot establish general model superiority. A and C also differ in both model and prompts. A broader comparison needs multiple cases, repeated runs with fixed prompts and settings, and independent scoring conducted without model labels where practical.

### Evidence of feedback and revision

In [B’s trace](logs/arad_lite_optimized_trace.json), call 2 identified two concrete issues in the 392-word draft. The Editor asked for more detail in the setting and first interaction with Dino and for a causal explanation of how Dino arrived in the station’s greenhouse. The Author revised the story in call 3 to 441 words and explained that Dino’s spacecraft deviated from its race route and crashed in the greenhouse after a malfunction. The Editor approved that revision in call 4 at 98.

The Storyteller’s 418-word narration in call 5 removed the spacecraft explanation. The final Editor in call 6 still returned `APPROVE`, `preserves_story: true`, and a score of 98. This is evidence that the semantic preservation check can miss the loss of a causal detail that an earlier review specifically requested. The original trace preserves the omission and both judgments.

### Arad input discrepancy

The assignment’s §7 sample input requests `کمک خواستن نشانه ضعف نیست` (asking for help is not a sign of weakness). The archived input requested a general lesson about listening to friends and cooperating to solve problems, and the `moral` field in all three archived comparative outputs matches it verbatim. The archived input also leaves `avoid` empty, whereas §7 excludes violence, intense fear, and death. The kind robot was listed as the favorite character but omitted from the archived `must_include` list, while §8 makes the robot explicit. [The source-aligned Arad input](examples/public/01_arad.json) retains the §7 moral, exclusions, and hopeful ending and explicitly includes the robot from §8. The [final Arad output](examples/submission/arad_sol_final_20261202.json) uses that input.

## Public test inputs and defaults

The [ten public input files](examples/public/) follow the profiles and requirements in §§7–8 of `LLMAgents_E2.pdf`. The schema takes one integer length target, so the JSON uses the midpoint of each approximate range. Arad has the exact 450-word target specified in §7. The table retains the original ranges for evaluation. For inputs 02–10, the `public_NN` identifier follows the sample pattern and each moral is a concise adaptation of the stated theme. Where unspecified, favorite characters are drawn from the stated interests, required elements, or case premise, and reading levels are inferred from age. An empty `avoid` means the case specifies no additional exclusions. The general safety policy still applies.

| Public case | Age | Source setting | Source range / JSON target | Required content or constraint | Inferred favorite character |
| --- | ---: | --- | --- | --- | --- |
| [01 Arad](examples/public/01_arad.json) | 7 | Space station | 400–500 / 450 | Small dinosaur, kind robot, hopeful ending. Exclude violence, intense fear, and death. | Given as kind robot |
| [02 Nika](examples/public/02_nika.json) | 5 | Underwater city | 200–250 / 225 | Turtle and a simple way to clean the sea. Use very simple language, as specified. | Sea turtle |
| [03 Tara](examples/public/03_tara.json) | 9 | Inventions lab | 500–600 / 550 | A robot that makes a mistake and makes amends. Exclude violence. | Robot |
| [04 Sam](examples/public/04_sam.json) | 6 | Colorful forest | 300–350 / 325 | Rabbit, bear, and a calm, hopeful ending. | Rabbit |
| [05 Kian](examples/public/05_kian.json) | 8 | School football match | 400–500 / 450 | A team with different abilities, cooperation, and fair losing. Exclude humiliation of the loser. | Football player |
| [06 Yalda](examples/public/06_yalda.json) | 7 | Magical kitchen | 350–450 / 400 | A small dragon who wants to bake a cake. Exclude danger and frightening fires. | Small dragon |
| [07 Raha](examples/public/07_raha.json) | 10 | Imaginary visit to a historic city | 500–600 / 550 | Asking questions and learning from the past. Keep invented historical events separate from fact. | Curious traveler |
| [08 Amirali](examples/public/08_amirali.json) | 5 | Train journey | 200–250 / 225 | A new friend, a simple travel problem, and the specified calm, simple tone. | Kind train from the case title |
| [09 Mahsa](examples/public/09_mahsa.json) | 8 | Magical garden | 400–500 / 450 | A plant that grows with care. Exclude unrealistic messages about nature. | Gardener |
| [10 Baran](examples/public/10_baran.json) | 9 | Imaginary city | 450–550 / 500 | A harmless mystery with understandable clues. Exclude violence and a frightening atmosphere. | Detective |

## Controlled final GPT-6.2 Sol evaluation

The CLI ran three cases sequentially on 2026-12-02 in the order Arad, Nika, Tara. All used the configured `gpt-6.2-sol` alias through GapGPT and the same optimized prompts. Limits were eight model calls and two Author revisions per story, with zero automatic retries. Each run finished successfully. The provider returned the backend model identifier `gpt-6.2-sol-2026-11-17`, which produced an alias mismatch warning. The configured alias stayed in use.

| Case | Output / trace | Calls / revisions | Editor scores (draft → final) | Input / output / total tokens | Trace elapsed | Final selection reason | Estimated USD |
| --- | --- | ---: | ---: | ---: | ---: | --- | ---: |
| Arad | [Output](examples/submission/arad_sol_final_20261202.json) / [trace](logs/arad_sol_final_20261202_trace.json) | 4 / 0 | 97 → 96 | 9,729 / 2,220 / 11,949 | 33.09 s | `final_review_approved` | $0.04166 |
| Nika | [Output](examples/submission/nika_sol_final_20261202.json) / [trace](logs/nika_sol_final_20261202_trace.json) | 4 / 0 | 95 → 95 | 8,251 / 1,270 / 9,521 | 21.35 s | `final_review_approved` | $0.02920 |
| Tara | [Output](examples/submission/tara_sol_final_20261202.json) / [trace](logs/tara_sol_final_20261202_trace.json) | 4 / 0 | 96 → 98 | 10,762 / 2,519 / 13,281 | 34.36 s | `final_review_approved` | $0.04671 |
| **Total** | | **12 / 0** | | **28,742 / 6,009 / 34,751** | | | **$0.11757** |

The estimate applies the previously documented uncached OpenAI standard text rates of $2 per million input tokens and $10 per million output tokens. GapGPT charges were unavailable. The scores in this table are internal Editor results. [OpenAI documentation for GPT-6.2 Sol](https://developers.openai.com/api/docs/models/gpt-6.2-sol#pricing)

### External AI-assisted subjective evaluation

The project owner supplied the following ChatGPT-assisted scores for the final stories using the assignment rubric. This external assessment is separate from the in-run Editor scores above. Human evaluation and official course grading are separate processes.

| Criterion | Maximum | Arad | Nika | Tara |
| --- | ---: | ---: | ---: | ---: |
| Personalization | 20 | 19 | 19 | 20 |
| Requirements compliance | 15 | 15 | 15 | 15 |
| Narrative coherence | 15 | 13 | 14 | 14 |
| Age appropriateness | 15 | 14 | 14 | 14 |
| Safety and moral | 10 | 10 | 10 | 10 |
| Creativity | 10 | 9 | 8 | 9 |
| Persian writing | 5 | 4 | 4 | 5 |
| Read-aloud quality | 5 | 5 | 4 | 4 |
| Execution and output | 5 | 5 | 5 | 5 |
| **Total** | **100** | **94** | **93** | **96** |

The mean external subjective score is **94.33/100**, rounded from `(94 + 93 + 96) / 3`.

- **Arad.** The projected dinosaur brings astronomy and dinosaurs into the problem itself. Arad’s decision to ask the robot for help makes the moral part of the resolution. The moving shadow and direct dialogue give the story a lively read-aloud rhythm. The sequence of three floor plates and separate projected body parts takes some effort to picture on a first reading.
- **Nika.** The turtle, colorful fish, and underwater city are active parts of the cleanup. The current and the two yellow stones provide a concrete solution, and the short sentences suit a five-year-old. The collection sequence is straightforward, with similar sentence rhythms as each helper takes a turn.
- **Tara.** The missing labels connect the robot’s mistake to a specific consequence. The photo clues and reassembly show both Tara and the robot doing the repair, and the final label provides a callback. The airflow explanation and alignment of the last pieces put more demand on a listener than the dialogue does.

### Independent word-count verification

The final JSON files were parsed independently of the CLI, and only the decoded `story` field was counted. For each story, Python’s whitespace-separated count (`len(story.split())`) matched the project’s Persian counter and the `word_count` event at the final selection’s source call. The Persian counter recognizes letter and digit runs, keeps half-spaces and combining marks within words, and treats punctuation as a boundary. Character counts below are Unicode code-point counts of the same decoded field. UTF-8 byte counts, JSON file lengths, and API token totals are separate measures. Percentage deviation is `(actual − target) / target × 100`. The acceptance ranges are from page 6, §8 of `LLMAgents_E2.pdf`.

| Case | Page 6 range | Requested target | Whitespace words | Persian counter | Selected trace words | Unicode characters | Deviation from target | Range compliance |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| Arad | 400–500 | 450 | 411 | 411 | 411 | 2,060 | −8.67% | Pass |
| Nika | 200–250 | 225 | 227 | 227 | 227 | 1,089 | +0.89% | Pass |
| Tara | 500–600 | 550 | 520 | 520 | 520 | 2,680 | −5.45% | Pass |

### Content and artifact verification

- Each output has the exact five fields, the original `story_id`, and the exact input moral. The age ranges are `6-8`, `4-6`, and `8-10` in input order. The same age calculation retains its lower bound of zero.
- Arad asks the kind robot for help with the dinosaur projection. The small dinosaur participates at the space station, the ending looks forward to another project, and the story contains no violence, intense fear, or death. Nika uses simple language and works with a sea turtle and fish to clear litter with a basket in an underwater city. Tara takes responsibility after the robot removes essential labels in the inventions lab. The robot helps identify and relabel the parts, and the story contains no violence.
- Each final output matched the Storyteller reply selected in its trace. The three outputs, three traces, and three local audits passed the secret and contact-pattern scan. The CLI also wrote local audit files `story-a495ab79129e4587abc0b1169318db9b.json`, `story-eef242f5a6f44d928256bf5b9cef0ee0.json`, and `story-b1ef4ea900af4ef280e087ba27bb1b63.json` in run order.

## Submission readiness

- Git permits the three reviewed comparison traces and three reviewed final submission traces by exact filename. The failed trace, routine audit logs, and `.env` remain ignored. Future traces need review before inclusion.
- The project owner confirmed that the professor explicitly approved GapGPT in place of AvalAI. The archived comparison and final runs used the approved provider. The underlying client remains configurable for OpenAI-compatible providers.
- Section 11 requires at least three distinct sample inputs with generated outputs. The final Arad, Nika, and Tara pairs satisfy that count. The archived Gemini B trace supplies the feedback and revision evidence because the final Sol runs each received initial approval.
- A pre-publication dry run in a temporary Git repository identified 55 eligible files. The audit checked the exact trace allowlist, scanned the publication set for configured secrets and credential patterns, and checked all 34 relative links. All 60 tests passed from a snapshot containing only the publication files, using the existing virtual environment and no `.env`. The project directory has no Git metadata, so a local commit history and staging area were unavailable for review.
- Section 12 calls for a GitHub repository named `LLM_Agent_Assignment_2_{student_id}`, access for the instructor, and submission of the link. Repository publication and submission are pending.

## Limitations

- **Sample size.** Each comparison configuration was run once on the same historical Arad input. The three final runs cover three public cases once each, so the results do not establish model superiority or performance across hidden cases.
- **Subjective evaluation.** Story quality, age fit, and read-aloud quality require judgment. The external figures reflect the supplied ChatGPT-assisted assessment. Repeated independent human evaluations could yield different scores.
- **Semantic preservation and safety.** Schema checks, exact moral matching, and the fallback policy enforce specific constraints. Narrative preservation and broad content safety still depend on model judgment. In the Gemini revision trace, the final Editor missed a lost causal explanation.
- **Provider dependence.** Live generation depends on provider availability, model access, latency, and the provider’s response behavior. The recorded results reflect the tested GapGPT setup and model aliases.
- **Billing.** The traces record reported usage. The cost calculations use published standard text prices as reference assumptions. Actual GapGPT billing was unavailable and could differ.

## Conclusion

The workflow produces validated Persian stories through drafting, rubric-based review, and read-aloud adaptation with explicit limits and fallbacks. The three final examples meet the checked input, output, and length requirements on the approved GapGPT setup. The archived Gemini run demonstrates concrete feedback and revision and records a preservation failure that explains the need for continued review. The story files, traces, and offline tests provide the evidence for the submission.
