# AGENTS.md

## What this project is for

Rain Model Lab is Rustam Rainchuk’s public case study in agentic engineering. He wanted to find out which local LLMs on his home server could handle tasks he actually gives to agents, including document extraction, multilingual writing, summaries, filtering, and tool selection. The project shows how he directed agent work, how the evals were built, and what he learned. Favor clear explanations and links to the evidence.

## How it was built

| Owner or tool | Role |
| --- | --- |
| Rustam Rainchuk | Set the questions, chose tasks from real use, and set the limits on what agents could do. |
| Adam in OpenClaw | Coordinated the agents and reviewed the results before publication. |
| Gemini Argon via Antigravity CLI | Implemented and ran the November benchmark campaign, including the eval suite and experimental router. |
| Gemini Hydrogen | Reviewed the work independently. Its findings became regression tests. |
| Claude Code with Claude Opus 5.5 | Helped prepare the repository for public release and co-authored the publication documentation commit. |
| Python and Ollama | Python ran the evaluation and routing code. Ollama served the models on the home machine. |

Check the [work log](WORKLOG.md), [implementation handoff](2026-11-17-handoff.json), and [publication commit](https://github.com/rust-rain/rain-model-lab/commit/0665d4900d2fc512af822f1ac18fdae8018f2e7e) before adding or changing attribution.

## How the evals were made

- Start from a task Rustam actually gives an agent. When a model gets it wrong, reduce the failure to a small synthetic example and specify the output or behavior that would count as correct.
- Keep observed failures in the development split. Reserve unseen cases for held-out evaluation and keep them out of prompt and validator tuning. Follow [EVALUATION.md](EVALUATION.md) for staging, review, and promotion. Use synthetic data for public examples.
- Take [the recorded benchmark results](2026-11-17-aggregate-results.json) as a snapshot. Preserve the original inputs, scoring rules, and results when comparing new runs. Document any changes to the protocol separately.

## What the experiment taught us

- Matching the schema is a weak test on its own. A live extraction produced valid JSON with an incorrect value. The router marks LLM outputs for semantic review, and the eval inspects generated code and tool plans without executing them.
- Model choice depends on the task. Gemma 4 12B was a practical default for extraction and multilingual drafts in these runs. gpt-oss 20B solved all six car-filtering cases and passed both read-only tool-planning cases, which the other models in the regression suite passed too, while Qwen3.8 27B had the highest core score and needed some system RAM. See the [benchmark report](2026-11-17-local-model-report.md) for the measurements and limits.
- A failure found in review is worth turning into a test. See the [review regressions](test_review_regressions.py) for how independent findings became checks the next agent could run.

## Work spec-first and test-first

1. Read the relevant [benchmark spec](2026-10-11-benchmark-spec.md) or [execution spec](2026-11-15-execution-spec.md). Before editing, state the intended behavior, scope, and acceptance checks in a short spec. Extend the existing spec when the behavior belongs there.
2. Start a behavior change with a failing test or eval case that demonstrates the gap. Then implement the smallest change that passes it and run the relevant existing checks. For documentation changes, define the claims and sources to verify before editing, then check links and examples.
3. For Python changes, run the focused tests and use `python3 -m unittest discover -p "test_*.py"` for the wider suite. Run `python3 eval_suite.py validate --dataset eval_dataset.jsonl --self-check` for dataset changes. Report the checks actually run and any that require hardware or a model runtime.
4. Keep changes and diffs small. Explain why the change was made and preserve evidence for the next person or agent picking up the work.

## Reviews and handoffs

Keep reviews easy to read on mobile. Do the authorized terminal and Git work yourself. When a decision is needed, put it first and make it answerable in one reply. For review, link directly to the branch or diff and summarize the result, verification, any blocker, and what needs his attention. Leave enough in the branch or work log for another agent to resume without the original chat.
