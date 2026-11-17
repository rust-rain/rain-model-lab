# Local model evaluation execution specification

## Objective
Determine which locally runnable models suit Ray's extraction, multilingual writing, transcript/document summarization, coding and constrained tool-use workflows on the RTX 4060 Ti 16 GB server. Produce observed per-task quality, latency and memory evidence, not a ranking inferred from installation or model names.

## Existing state and preservation
Read rain-os README/PRINCIPLES/INVENTORY/DECISIONS and this project's README/TODO/WORKLOG/OPERATIONS/benchmark specification. Original lab server checkout is clean at f174357; preserve it until reviewed changes can be fast-forwarded. Existing three model downloads are recorded complete; verify actual artifacts via a live Ollama API before inference. No credentials copied to server.

## Execution
1. Capture live state and reuse installed runtimes. Start existing localhost-only Ollama as lab, avoiding duplicate processes.
2. Prepare Ubuntu-recommended NVIDIA 595 open compute driver using signed precompiled modules and the already installed current kernel. Simulate package changes first; no network/SSH/Tailscale/OpenClaw modifications, no Secure Boot disablement. Do not reboot without coordinating with Ray. Verify signing and actual inference after reboot.
3. Extend the existing standard-library benchmark minimally for model/runtime metadata, sampled telemetry, bounded tests, preserved raw output and repeatable task-level summaries. Record sampled peaks and sampling interval; never label a CPU/offloaded run full GPU without evidence. Keep timeout/failure trials in denominators. Strict evaluator failures get separate semantic review, never silent reclassification.
4. Smoke-test Qwen3.5 9B, Gemma 4 12B and gpt-oss 20B, then run ten frozen cases with warm-up and three repetitions where feasible. Pin digests, quantization, context, seed, thinking and generation settings. Separate cold-load time, visible-content latency and native token counters.
5. Verify official availability/license/runtime support of a current 27B Qwen candidate; prefer Qwen3.8-27B only if actually suitable. Use conservative context/quantization and stop on memory pressure or unusable latency. Preserve partial results.
6. Add a few frozen synthetic coding and mock-tool/constraint cases plus multilingual/summary gaps, keeping model-only behavior distinct from executing tools. Review representative raw outputs. No large evaluation framework.

## Delegation
Antigravity CLI performs a bounded harness improvement in an isolated project checkout and returns a diff/test evidence. Parent reviews changes and executes controlled server operations. Session permissions are limited to the project and specific tests; no blanket tool-approval bypass.

## Acceptance and failure behavior
- Existing tests pass; meaningful new checks cover telemetry missing-data/failure handling and valid summary denominators.
- Model recommendations require actual successful inference and reviewed task evidence. Missing driver, OOM, unsupported model and timeouts are explicit outcomes.
- Save raw synthetic outputs locally outside Git; commit only reviewed code, synthetic cases and aggregate report. Update WORKLOG/TODO with exact completed/open work and reproducibility details.
- Benchmark work can pause for a coordinated reboot or MOK enrollment. Continue independent preparation while blocked, leaving a precise continuation record.
