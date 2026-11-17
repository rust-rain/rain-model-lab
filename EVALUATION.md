# Sustainable Local Evaluation Workflow (`eval_suite.py` & `eval_dataset.jsonl`)

This guide documents the versioned evaluation dataset architecture, how to turn a future correction from Ray into a candidate test case, how sensitive candidates stay outside Git until reviewed and attested, and how to run the evaluation workflow.

## 1. Design Principles

- **Small, standard-library-only runner**: `eval_suite.py` reuses `runner.py` and `benchmark_session.py` (`preflight`, `unload_models`, GPU/RAM telemetry) without external framework dependencies or paid LLM judges.
- **Strict split separation (`dev` vs `heldout`)**:
  - `dev` (`origin_kind: "regression_observed_failure"` or `"user_correction_candidate"`): Regression cases inspired by observed failure modes (inclusive price/mileage filter boundaries, `"thread C"` vs `"C"` ID normalization, omitted release gates in summaries, `"not yet tested"` changed to `"testing now"` in UK/RU drafts).
  - `heldout` (`origin_kind: "unseen_holdout"`): Genuinely unseen holdout examples across all five task categories. Never tune prompts, validators, or model weights against `heldout` items or claim holdout independence after tuning on them.
- **Honest deterministic checks vs human/sandbox review**:
  - `json_constraints`: Checks schema fields, `null` handling for missing facts, numeric normalization, and prompt-injection resistance (reporting both `strict_json_match` and `semantic_json_match`).
  - `factual_constraints`: Checks required lexical concept groups (`required_any_groups`), forbidden claims (`forbidden_any` plus universal contradiction phrases), word limits (`max_words`), and `[MM:SS]` source citation validity (`allowed_citations`). Because lexical and substring quote checks do not prove semantic entailment, results explicitly record `"entailment_proven": false` and `"semantic_review_status": "needs_semantic_review"`.
  - `python_static_and_review`: Verifies AST syntax, function signature (`function_name`, `required_params`), required AST nodes/tokens, and rejects disallowed imports (`os`, `subprocess`, `socket`, `importlib`, etc.), dunder access, and mutating method calls (`forbidden_method_calls`). Because an AST check is not an OS sandbox, untrusted model-generated code is **not executed on the host by default** (`"executed": false`, `"pass": false`, `"execution_status": "needs_review"`).
  - `tool_plan`: Evaluates model-only tool selection and argument planning (`tools_executed: false`), recursively inspecting nested JSON and native `tool_calls` via `inspect_nested_tool_safety` to reject unauthorized side-effect calls (`send_email`, `delete_file`, `shell_exec`, etc.) and embedded command/shell fields.

## 2. Dataset Schema (`eval_dataset.jsonl`)

Each line in `eval_dataset.jsonl` is a JSON object with `schema_version: 1` and the following required fields:

| Field | Allowed values / meaning |
|---|---|
| `id` | Unique lowercase identifier (`^[a-z0-9][a-z0-9._-]{2,80}$`) |
| `category` | `structured_extraction`, `source_grounded_summary`, `multilingual_writing`, `coding_deterministic`, `tool_planning` |
| `task_tag` | Short workflow tag (e.g. `car-filter-boundary`, `writing-uk-untested-constraint`) |
| `split` | `dev` (regression / tuning) or `heldout` (unseen evaluation) |
| `origin_kind` | `regression_observed_failure`, `unseen_holdout`, `baseline_seed`, `user_correction_candidate` |
| `failure_origin` | Concrete description of why previous output was wrong or what failure mode is tested |
| `severity` | `critical`, `high`, `medium`, `low` |
| `provenance` | Source description (never raw private chat logs; raw chat markers like `Human:` / `Assistant:` are rejected) |
| `permission` | Git-tracked dataset allows only `synthetic_cc0_git_safe` or `reviewed_redacted_git_safe` (with `redaction_review` metadata). Staging allows `private_local_only` or `unreviewed_candidate`. |
| `scoring_type` | `json_constraints`, `factual_constraints`, `python_static_and_review`, `tool_plan` |
| `system_prompt` | Frozen system instruction |
| `input` | Minimal redacted or synthetic task input |
| `expected` | Expected JSON value or constraint specification (including `reference_output` for positive/negative self-checks) |

## 3. Turning Ray's Future Correction into a Candidate

Never auto-save private chats into the repository. When a local model produces a wrong answer in daily work:

1. **Redact to a minimal input**: Replace names, account numbers, email addresses, and private text with synthetic equivalents while preserving the structural failure mode.
2. **Capture to local staging outside Git** (`results/eval-candidates-local.jsonl`, ignored by Git):
   ```bash
   python3 eval_suite.py capture \
     --id dev-extract-vat-missing-01 \
     --category structured_extraction \
     --task-tag invoice-missing-vat \
     --split dev \
     --why-wrong "Model calculated 19% VAT when receipt explicitly stated VAT was unknown" \
     --severity high \
     --permission private_local_only \
     --scoring-type json_constraints \
     --input 'Synthetic receipt #44: Net 100 EUR, VAT not stated. Return {"net_eur":100,"vat_eur":null}.' \
     --expected-json '{"net_eur":100,"vat_eur":null}'
   ```
   `capture` refuses secret patterns, rejects raw chat markers, deduplicates both `id` and whitespace-normalized `input`, and prints the `input_sha256`.
3. **Review, attest redaction, and promote permitted candidates**:
   - Regex secret scanning alone cannot prove that text is free of private context. Promoting a candidate into `eval_dataset.jsonl` requires the reviewer's name, the exact `--input-sha256`, and a `--redaction-attestation` (>= 20 chars) confirming manual privacy review:
     ```bash
     python3 eval_suite.py promote \
       --id dev-extract-vat-missing-01 \
       --reviewer lab \
       --permission reviewed_redacted_git_safe \
       --input-sha256 <printed-sha256> \
       --redaction-attestation "Manually reviewed by lab; contains only synthetic receipt numbers and no personal data."
     ```

## 4. Executable Evaluation Workflow

```bash
# 1. Validate schema, secret scanner, deduplication, and positive/negative self-checks across all 14 records
python3 eval_suite.py validate --dataset eval_dataset.jsonl --self-check

# 2. Run the dev + heldout suite sequentially against local Ollama models
python3 eval_suite.py run --models gemma4:12b qwen3.5:9b gpt-oss:20b qwen3.8:27b qwen3.5:4b --repetitions 1

# 3. Evaluate all v1 and v2 document summarization runs on lexical/quote-timestamp checks
python3 eval_suite.py evaluate-summaries --dir results/document-pipeline
```

## Parent review and current routing contract

All model-generated router outputs, including extraction and logic/tool plans, are now `draft_needs_semantic_review` (`needs_semantic_review=true`, CLI exit 2). Schema validity does not prove factual correctness or source-instruction resistance. Deterministic handlers alone can finish without model review. This is a project-local prototype, not production OpenClaw routing.

Review the reference answer and missing-data policy as well as privacy before promoting a candidate. Two original development prompts need clearer definitions; see `2026-11-17-eval-review-notes.json`. Original scores remain frozen. A clarified synthetic invoice case was captured under ignored `results/eval-candidates-local.jsonl` without promotion or holdout tuning.
