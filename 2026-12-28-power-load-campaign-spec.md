# Overnight power load and VRAM linearity campaign

Prepared 2026-12-28 (Europe/Berlin).

## Goal

Collect controlled, repeatable wall-power measurements across idle baselines, VRAM allocation sweeps (idle and bandwidth-active), synthetic GPU compute duty cycles, CPU-only load sweeps, realistic Ollama LLM workloads, and combined stress on `ai-home-server` (`RTX 4060 Ti 16 GB`, `Ryzen 7 5800X`).

The results answer two questions:
1. Is power draw linear or non-linear across VRAM occupancy (`10 %` to `99 %`), GPU compute utilization (`10 %` to `100 %`), and CPU worker count (`2` to `16` threads)?
2. What do realistic local LLM usage patterns (4B/12B/20B/27B offload, burst chat vs. continuous generation vs. quiet heartbeat) actually draw at the wall, and what does each cost per month at `0.479 EUR/kWh` (current Grünwelt tariff) and `0.35 EUR/kWh` (reference tariff)?

```mermaid
flowchart LR
    A["Block A: Baselines\n(no model, gemma4:12b)"] --> B["Block B: VRAM Idle\n(10%..99%)"]
    B --> C["Block C: VRAM Active\n(10%..99% D2D)"]
    C --> D["Block D: GPU Duty\n(10%..100% SGEMM)"]
    D --> E["Block E: CPU Only\n(2..16 workers)"]
    E --> F["Block F: Ollama LLMs\n(4B/12B/20B/27B)"]
    F --> G["Block G: Combined + Restore\n(CPU50+GPU100, gemma4:12b)"]
    A & B & C & D & E & F & G --> P["phases.jsonl"]
    L["power-logger + anker-plug"] --> DB[("power.db")]
    P & DB --> R["load_report.py\n(steady-state + OLS fit)"]
    R --> OUT["report.md & report.json"]
```

## Scope

- In: synthetic VRAM allocation/bandwidth sweeps via `ctypes` (`libcudart.so.12`, `libcublas.so.12`), FP32 `cublasSgemm` duty-cycled GPU compute, `stress-ng` CPU sweeps, Ollama LLM inference scenarios, thermal watchdog, automatic restore of `ollama-rain-model-lab.service` and `ollama-keep-primary.timer`, read-only report generation with OLS linearity analysis.
- Out: switching or automating the Anker smart plug, changing GPU power limits or BIOS settings, moving Adam onto the server.

## Schedule (full mode, ~5.0 hours)

| Block | Phase | Workload | Target | Duration |
| --- | --- | --- | --- | --- |
| A | `A1_idle_no_model` | Ollama stopped | 0 % VRAM | 10 min |
| A | `A2_idle_gemma4_12b` | `gemma4:12b` (`num_ctx: 262144`) loaded, idle | ~11 GB VRAM | 10 min |
| B | `B1_vram_idle_10` .. `B7_vram_idle_99` | `cudaMalloc` + `cudaMemset`, held idle | 10, 25, 50, 75, 90, 95, 99 % VRAM | 7 × 6 min (42 min) |
| C | `C1_vram_active_10` .. `C7_vram_active_99` | Tight `cudaMemcpyAsync` D2D across full buffer | 10, 25, 50, 75, 90, 95, 99 % VRAM | 7 × 6 min (42 min) |
| C | `C_cooldown` | Idle cooldown | 0 % | 3 min |
| D | `D1_gpu_duty_10` .. `D4_gpu_duty_75` | FP32 `cublasSgemm` (4096×4096) duty-cycled (~200 ms window) | 10, 25, 50, 75 % | 4 × 8 min (32 min) |
| D | `D5_gpu_duty_100` | Continuous FP32 `cublasSgemm` | 100 % | 10 min |
| D | `D_cooldown` | Idle cooldown | 0 % | 4 min |
| E | `E1_cpu_2` .. `E4_cpu_16` | `stress-ng --cpu N` (GPU idle) | 2, 4, 8, 16 workers | 4 × 6 min (24 min) |
| E | `E_cooldown` | Idle cooldown | 0 % | 3 min |
| F | `F1_llm_small_4b_continuous` | `qwen3.5:4b`, `num_ctx: 8192`, back-to-back | ~256 tok | 15 min |
| F | `F2_llm_12b_chat_burst` | `gemma4:12b`, `num_ctx: 262144`, 1 prompt / 30 s | ~200 tok | 20 min |
| F | `F3_llm_12b_heavy_continuous` | `gemma4:12b`, `num_ctx: 262144`, back-to-back | ~400 tok | 20 min |
| F | `F4_llm_20b_heavy_continuous` | `gpt-oss:20b`, `num_ctx: 8192`, back-to-back | ~300 tok | 20 min |
| F | `F5_llm_27b_cpu_gpu_spill` | `qwen3.8:27b`, `num_ctx: 8192`, back-to-back | ~200 tok (RAM spill) | 15 min |
| F | `F6_llm_12b_light_heartbeat` | `gemma4:12b`, `num_ctx: 262144`, 1 prompt / 180 s | ~150 tok | 15 min |
| G | `G1_combined_cpu50_gpu100` | 8 CPU workers + 100 % GPU GEMM | combined peak | 8 min |
| G | `G2_post_cooldown_restore` | Restore Ollama + `gemma4:12b`, cooldown | idle | 7 min |

Total: **300 min (5.0 h)**, excluding brief model load/unload transitions between Block F phases.

Smoke mode (`--mode smoke`, ~3 min) exercises one representative phase per workload class (`vram_idle` 50 % and 99 %, `vram_active` 50 %, `gpu_duty` 50 % and 100 %, `stress-ng` 8 workers, `qwen3.5:4b` continuous) before starting the full run.

## Safety and isolation

- **VRAM headroom:** `plan_vram_alloc_bytes` caps allocations at `free_bytes - 192 MiB`. If `cudaMalloc` fails at the requested size, the allocator steps down by `64 MiB` until it succeeds and records exact achieved MiB and `%` of total VRAM.
- **Thermal watchdog:** Checked every 5 s using NVML GPU temperature and `k10temp` CPU temperature. Limits: **GPU ≥ 83 °C** or **CPU ≥ 90 °C** sustained for **15 s**. On trip, the step aborts immediately with `thermal_abort`, cools down for 5 min (30 s in smoke mode), and skips remaining hotter steps in the same block.
- **Smart plug untouched:** No code path talks to or switches the Anker plug.
- **Ollama restore:** `load_campaign.py` pauses `ollama-keep-primary.timer` and creates `/var/lib/ollama-keep-primary/pause` during the campaign, explicitly unloads each Block F model (`keep_alive: 0`), and restores `ollama-rain-model-lab.service`, `ollama-keep-primary.timer`, and `gemma4:12b` inside a `finally` block and via systemd `ExecStopPost`.

## Analysis and acceptance checks

- **Settling rule:** Discard the first `60 s` of each phase (steady-state window `[start_ts + 60, end_ts]`) in full mode so ramp-up and model loading do not bias averages (`5 s` in smoke mode).
- **Read-only join:** `load_report.py` opens `/var/lib/power-logger/power.db` with `mode=ro` and `PRAGMA query_only=ON`. Plug wall watts are joined to the nearest sample within 30 s (`Rest = wall_w - cpu_w - gpu_w`, never counting missing sensors as `0`).
- **Linearity analysis:** Ordinary least-squares (OLS) regression reports `slope`, `intercept`, `R²`, and `max_abs_residual` for:
  1. Idle VRAM (`%` vs. wall W and GPU W)
  2. Active VRAM bandwidth (`%` vs. wall W and GPU W)
  3. GPU compute duty (`%` vs. wall W and GPU W)
  4. CPU worker load (`workers` vs. wall W and CPU W)
- **Acceptance checks:**
  - [ ] Unit tests in `test_power_load_campaign.py` pass without a GPU on Linux.
  - [ ] Live smoke test allocates ~50 % and ~95–99 % VRAM without OOM, drives GPU duty ~50 % and ~100 %, shows a clear wall-power rise in `power.db`, generates `report.md` and `report.json`, and restores `gemma4:12b`.
  - [ ] Full overnight run executes detached via `systemd-run`, with `power-logger`, `anker-plug`, and `power-dashboard` all staying `active`.
