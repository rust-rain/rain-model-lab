# To-do

Last checkpoint: 2026-11-17. Local GPU evaluation, candidate benchmarks, ASR fix, Summarization v2 (dev + independent holdout), sustainable evaluation suite (`eval_suite.py` + `eval_dataset.jsonl`), project-local router (`local_router.py`), localhost-only Ollama systemd service (`ollama-rain-model-lab.service`), and final German report (`2026-11-17-local-model-report.md`) are complete. All 35 unit and regression tests pass.

## Done

- [x] Read rain-os inventory, principles and decisions.
- [x] Save a first GitHub checkpoint before research.
- [x] Inspect a targeted sample of accessible ChatGPT task history.
- [x] Research runtime options, model cards, licenses and memory feasibility.
- [x] Create synthetic smoke cases and draft workflow specification.
- [x] Restore host command execution using sandbox escalation.
- [x] Confirm SSH authentication and inspect live GPU, RAM, disk, OS, driver and sudo.
- [x] Create dedicated private rain-model-lab repository.
- [x] Verify runner syntax, evaluator tests and fixture self-check locally and on server.
- [x] Install user-local Ollama (`0.40.3`) and `llama.cpp` (`b11429`) with pinned versions and checksums.
- [x] Install isolated Python helper environment; verify Docling, faster-whisper and yt-dlp imports/versions.
- [x] Repair PyTorch/torchvision CUDA-wheel mismatch; verify CPU and CUDA (`5.41s`) PDF conversion checks.
- [x] Activate signed NVIDIA `595.99.02` compute driver under kernel `7.0.0-43-generic` with Secure Boot enabled; verify `nvidia-smi` and true GPU residency.
- [x] Run baseline campaign (`qwen3.5:9b`, `gemma4:12b`, `gpt-oss:20b` x 48 core trials, 9 native tool trials, 12 schema holdout trials, v1 summaries, manual reviews).
- [x] Clean up stale `qwen3.8:27b` downloader state (`PID 9436` verified not running), run 2048-context smoke test (`51/66` layers on GPU), and complete full 4096-context core, native-tool, parsing, writing, and v2 transcript evaluations.
- [x] Inspect official Ollama/HuggingFace sources for additional candidates under the 30-minute download bound; document why `gemma4:26b`/`31b` (~72–80 min at `4.32 MB/s`) and `deepseek-r1:14b` (~35 min) were deferred; download and evaluate `deepseek-r1:8b` and `qwen3.5:4b`.
- [x] Diagnose and fix `asr_probe.py` (`PyAV 19.0.1` removed `metadata_errors` kwarg used by `faster-whisper 1.2.1`); decode WAV to 16 kHz mono `float32` `ndarray` and complete all four CUDA ASR smoke checks.
- [x] Run Summarization v2 (`summarize_document.py`) across baseline and additional models on both `fixtures/2026-11-15-synthetic-meeting.txt` and the unseen holdout `fixtures/2026-11-17-holdout-incident-review.txt`, keeping v1 results immutable.
- [x] Build sustainable evaluation dataset (`eval_dataset.jsonl`), guide (`EVALUATION.md`), and runner/capture/promote CLI (`eval_suite.py`) with `needs_semantic_review` and static AST `needs_review` gates.
- [x] Implement and verify project-local router (`local_router.py` + `config/local_routing.json`) with dry-run, deterministic-first Python handling, bounded repair/fallback, `draft_needs_semantic_review`, and explicit escalation state.
- [x] Install and verify localhost-only `ollama-rain-model-lab.service` (`127.0.0.1:11434`) and document server migration readiness without touching OpenClaw production config.
- [x] Deliver final German report (`2026-11-17-local-model-report.md`), Git-safe aggregate export (`2026-11-17-aggregate-results.json`), and handoff receipt (`2026-11-17-handoff.json`).

## Next actions (human / parent review)

- [ ] Parent Adam reviews changes in `/home/agent/Desktop/code/rain-model-lab` and publishes reviewed commits from the authenticated Dell checkout (keeping `/home/lab/code/rain-model-lab` clean until fast-forwarded by Git bundle).
- [ ] Improve synthetic PDF fixture layout/grid structure and evaluate Docling table-preservation settings before relying on automated PDF table extraction.
- [ ] Collect short permitted human-speech clips in DE/EN/RU/UK and compare `faster-whisper` `small` vs `large-v3` / `turbo` before using local ASR for Russian/Ukrainian.
- [ ] Optional: schedule an unhurried background pull of `gemma4:26b` (`18.66 GB`, ~75 min at `4.3 MB/s`) if a head-to-head MoE offload comparison against `qwen3.8:27b` is desired.
