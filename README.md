# rain-model-lab

Private experiments and personal workflow benchmarks for Rustam Rainchuk's `ai-home-server`.

Start with [`2026-11-17-local-model-report.md`](2026-11-17-local-model-report.md), [`TODO.md`](TODO.md) and [`WORKLOG.md`](WORKLOG.md) when resuming. Research and benchmark specifications explain the choices; never infer deployed state from a plan.

## Hardware and Active Runtime (Verified 2026-11-17)

- `ai-home-server`, Ubuntu 26.04.1 LTS, kernel `7.0.0-43-generic`.
- NVIDIA GeForce RTX 4060 Ti (`16380 MiB` = `16.00 GiB` VRAM), signed Ubuntu driver `595.99.02` active with Secure Boot enabled.
- `30988 MiB` (`30.26 GiB`) RAM; `331 GiB` free disk space on `/`.
- Passwordless sudo is active for `agent` on this server (earlier October notes stating otherwise are historical).
- Localhost-only systemd service `ollama-rain-model-lab.service` (`127.0.0.1:11434`, `User=lab`, Ollama `0.40.3`, `OLLAMA_NO_CLOUD=1`, `OLLAMA_NUM_PARALLEL=1`, `OLLAMA_MAX_LOADED_MODELS=1`, `OLLAMA_CONTEXT_LENGTH=4096`) is installed, enabled, and verified.

## Evaluated Models and Practical Routing

Evaluated one model at a time on RTX 4060 Ti (`16.00 GiB` VRAM):
- `gemma4:12b` (`Q4_K_M`, `8.02 GB` artifact, `8730 MiB` = `8.53 GiB` sampled peak VRAM, `full_gpu`): provisional everyday default for structured extraction, DE/EN/RU/UK drafts, and quote-backed summaries.
- `gpt-oss:20b` (`MXFP4`, `13.79 GB` artifact, `12430 MiB` = `12.14 GiB` sampled peak VRAM, `full_gpu`): stronger multi-constraint filtering (`6/6` car-search) and read-only tool planning (`9/9` native tools, `12/12` schema holdout).
- `qwen3.8:27b` (`Q4_K_M`, `17.74 GB` artifact, `51/66` layers on GPU, `14336 MiB` = `14.00 GiB` sampled peak VRAM + `7573 MiB` = `7.40 GiB` RAM, `partial_gpu_offload`): highest core accuracy (`39/48` strict, `42/48` semantic) and `eval_suite.py` score (`9/11` auto-gradable + `3/3` static code pass), suitable as heavier fallback when `~20 tok/s` latency is acceptable.
- `qwen3.5:4b` (`Q4_K_M`, `3.32 GB` artifact, `3796 MiB` = `3.71 GiB` sampled peak VRAM, `full_gpu`): fast short-task fallback (`0.39s` median warm latency, `12/12` schema holdout), not suitable for long map-reduce summaries.
- `qwen3.5:9b` (`Q4_K_M`, `6.55 GB` artifact, `6388 MiB` = `6.24 GiB` sampled peak VRAM, `full_gpu`): fast (`0.56s`), but showed Russian reference omission (`K-18`), car-filter errors, and Ukrainian factual tense drift and awkward Russian phrasing.
- `deepseek-r1:8b` (`Q4_K_M`, `5.23 GB` artifact, `full_gpu`): not recommended for non-thinking JSON/tool workflows (ignores `think=false`, truncates at 1024 tokens on 7/16 core cases, template lacks `.Tools` support).

## Review boundary

Every LLM router result is a `draft_needs_semantic_review`, including schema-valid extraction and tool/logic plans. The live test accepted an injected value despite schema validity; no unattended critical extraction or production OpenClaw routing is approved. Deterministic handlers remain separate. See `2026-11-17-eval-review-notes.json` for two development-rubric ambiguities; do not reinterpret the scores as universal factual accuracy. Autostart is configured, but a post-install reboot test has not been performed.

## Contents

- `2026-11-17-local-model-report.md`: final German evaluation report, task mapping, limitations, and migration readiness.
- `2026-11-17-aggregate-results.json` & `2026-11-15-baseline-results.json`: Git-safe reproducibility and benchmark aggregates.
- `2026-11-17-handoff.json`: completion handoff receipt with changed files, commands, artifacts, and next steps.
- `eval_dataset.jsonl`, `eval_suite.py`, `EVALUATION.md`: sustainable `dev` vs `heldout` evaluation dataset, candidate capture/promotion CLI, and deterministic/review-gated evaluator.
- `local_router.py` & `config/local_routing.json`: project-local task router (deterministic Python first, bounded validation/repair/fallback, `draft_needs_semantic_review` gate, explicit escalation state).
- `config/ollama-rain-model-lab.service`: localhost-only systemd unit for Ollama.
- `runner.py`, `benchmark_session.py`, `run_campaign.py`, `native_tool_probe.py`, `parsing_probe.py`, `review_tasks.py`, `summarize_document.py`, `asr_probe.py`: benchmark and workflow probes.
- `test_runner.py`, `test_benchmark_session.py`, `test_document_pipeline.py`, `test_asr_probe.py`, `test_eval_suite.py`, `test_local_router.py`, `test_review_regressions.py`: 35 unit and regression tests.

## Boundaries

Keep weights, credentials, private documents and raw personal outputs outside Git. `results/` is ignored by Git; commit only reviewed code, synthetic fixtures, and concise aggregate summaries. No OpenClaw production routing, firewall, SSH, or Tailscale settings are modified by this project.
