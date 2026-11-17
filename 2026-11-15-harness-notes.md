# 2026-11-15 Harness Notes (`benchmark_session.py`)

## Overview
`benchmark_session.py` is a standard-library-only session supervisor around `runner.py` (which remains unchanged). It runs preflight checks against a local-only Ollama API (`127.0.0.1` / `localhost` / `::1`) and `nvidia-smi`, pins model digests and quantization levels before execution, unloads prior models between sequential runs, samples GPU/system/Ollama runtime telemetry on a background thread, supervises per-model wall-clock timeouts while preserving partial outputs, and computes denominator-preserving task and category summaries.

## CLI Options
- `--models`: One or more model tags (space- or comma-separated) executed sequentially.
- `--cases`: Path to frozen dataset JSON (default: `cases.json`).
- `--repetitions`: Measured repetitions per case (default: `3`).
- `--context`: Context length `num_ctx` forwarded to `runner.py` (default: `4096`).
- `--thinking`: Thinking mode (`off`, `low`, `medium`, `high`; default: `off`).
- `--max-tokens`: Maximum predicted tokens `num_predict` (default: `1024`).
- `--timeout`: Per-request timeout in seconds forwarded to `runner.py` (default: `180`).
- `--model-timeout`: Supervisor wall-clock timeout in seconds per model subprocess (default: `900`).
- `--output-dir`: Parent directory under which a unique `session-<timestamp>` directory is created with `exist_ok=False` (never overwrites an existing session).
- `--sample-interval`: Background telemetry sampling interval in seconds (default: `1.0`).
- `--allow-cpu`: Permits execution when `nvidia-smi` is unavailable/unready and explicitly labels `execution_mode` as `"cpu_experiment"` instead of `"gpu_required"`.
- `--preflight-only`: Performs preflight metadata/digest/GPU resolution and writes `session.json` without unloading models or running inference.

## Preflight, Unloading, and Telemetry Semantics
1. **Preflight without inference**: Queries `nvidia-smi` and Ollama `/api/version`, `/api/tags`, `/api/ps`, and per-model `/api/show`. Fails before any inference if `nvidia-smi` is unready (unless `--allow-cpu` is set) or if any model is missing a resolvable `digest` or `quantization_level`.
2. **Inter-model unloading**: Before each model run, inspects `/api/ps` (plus previously run session models), sends `POST /api/generate` with `{"model": ..., "keep_alive": 0}`, and polls `/api/ps` to verify zero models remain loaded before launching `runner.py`.
3. **Sampled telemetry and limitations**:
   - Samples `nvidia-smi` (`memory.used`, `memory.total`, `utilization.gpu`), `/proc/meminfo` (`MemTotal`, `MemAvailable`), and Ollama `/api/ps` (`size`, `size_vram`) at `--sample-interval`.
   - Missing or failed samples are recorded with `status: "unknown"` and `None` metrics (never coerced to `0`).
   - `observed_gpu_placement` (`full_gpu`, `partial_gpu_offload`, `cpu_only`, or `unknown`) is derived strictly from observed `/api/ps` `size_vram` and `size` values during the run, never inferred from model tags or CLI flags.
   - Sampled peaks are periodic observations at `--sample-interval` and are not exact continuous memory maxima; brief allocations between ticks or sub-interval spikes may be missed.

## Summary & Grading Rules
- **Warmup exclusion**: Warmup rows (`warmup == True` or `repetition == -1`) are recorded under `warmup` (including cold `load_duration_ns` and `wall_s`) and excluded from measured pass counts, category breakdowns, and latency/throughput medians.
- **Complete schedule denominator**: Total expected schedule is `1 + len(cases) * repetitions`. All `len(cases) * repetitions` measured trials remain in the denominator for overall and per-category pass rates. Missing, truncated, or timed-out trials count as failures.
- **Completion gating**: `benchmark_success` and `suite_complete` are `True` only when the subprocess exits with `0`, does not time out, has no corrupt JSONL lines, records the warmup trial, and records all expected measured trials.
- **Strict format vs. manual review**: Strict JSON match failures that produced an answer without transport/runtime error are surfaced under `manual_semantic_review` (`status: "pending_manual_review"`) and are never silently reclassified as passes.
