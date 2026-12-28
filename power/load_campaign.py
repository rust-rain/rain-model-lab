#!/usr/bin/env python3
"""Run the controlled overnight AI home server power characterization campaign.

Executes Blocks A-G (or a short smoke test), records phase boundaries to phases.jsonl,
respects thermal safety limits, never touches the smart plug, restores Ollama and
ollama-keep-primary.timer on exit, and generates report.md + report.json via load_report.py.
"""
from __future__ import annotations

import argparse
import json
import os
import signal
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

import gpu_load
import load_report
import power_logger as pl

OLLAMA_URL = "http://127.0.0.1:11434"
PAUSE_FILE = Path("/var/lib/ollama-keep-primary/pause")
PRIMARY_MODEL = "gemma4:12b"
PRIMARY_CTX = 262144
GPU_LOAD_SCRIPT = Path(__file__).with_name("gpu_load.py")

VRAM_FRACTIONS = (0.10, 0.25, 0.50, 0.75, 0.90, 0.95, 0.99)
SAMPLE_PROMPTS = (
    "Explain in clear German why power supply efficiency drops at very low idle loads, "
    "and list five practical measurements needed to verify a home server's monthly electricity cost.",
    "Summarize the trade-offs between keeping a 12B local language model permanently loaded in VRAM "
    "versus unloading it between requests. Cover latency, memory bandwidth, and energy draw.",
    "Draft a concise structured checklist comparing a fixed electricity tariff against a dynamic "
    "hourly tariff for a household with a small balcony solar array and battery storage.",
)


def build_schedule(mode: str) -> list[dict]:
    if mode == "full":
        phases: list[dict] = [
            {"name": "A1_idle_no_model", "block": "A", "kind": "idle_no_ollama", "duration_s": 600},
            {
                "name": "A2_idle_gemma4_12b",
                "block": "A",
                "kind": "idle_ollama",
                "model": PRIMARY_MODEL,
                "num_ctx": PRIMARY_CTX,
                "duration_s": 600,
            },
        ]
        for i, frac in enumerate(VRAM_FRACTIONS, 1):
            phases.append({
                "name": f"B{i}_vram_idle_{int(round(frac * 100))}",
                "block": "B",
                "kind": "vram_idle",
                "fraction": frac,
                "duration_s": 360,
            })
        for i, frac in enumerate(VRAM_FRACTIONS, 1):
            phases.append({
                "name": f"C{i}_vram_active_{int(round(frac * 100))}",
                "block": "C",
                "kind": "vram_active",
                "fraction": frac,
                "duration_s": 360,
            })
        phases.append({"name": "C_cooldown", "block": "C", "kind": "cooldown", "duration_s": 180})
        for i, (duty, dur) in enumerate(
            ((0.10, 480), (0.25, 480), (0.50, 480), (0.75, 480), (1.00, 600)), 1
        ):
            phases.append({
                "name": f"D{i}_gpu_duty_{int(round(duty * 100))}",
                "block": "D",
                "kind": "gpu_duty",
                "duty": duty,
                "duration_s": dur,
            })
        phases.append({"name": "D_cooldown", "block": "D", "kind": "cooldown", "duration_s": 240})
        for i, workers in enumerate((2, 4, 8, 16), 1):
            phases.append({
                "name": f"E{i}_cpu_{workers}",
                "block": "E",
                "kind": "cpu_stress",
                "workers": workers,
                "duration_s": 360,
            })
        phases.append({"name": "E_cooldown", "block": "E", "kind": "cooldown", "duration_s": 180})
        phases.extend([
            {
                "name": "F1_llm_small_4b_continuous",
                "block": "F",
                "kind": "ollama_load",
                "model": "qwen3.5:4b",
                "num_ctx": 8192,
                "interval_s": 0,
                "max_tokens": 256,
                "duration_s": 900,
            },
            {
                "name": "F2_llm_12b_chat_burst",
                "block": "F",
                "kind": "ollama_load",
                "model": PRIMARY_MODEL,
                "num_ctx": PRIMARY_CTX,
                "interval_s": 30,
                "max_tokens": 200,
                "duration_s": 1200,
            },
            {
                "name": "F3_llm_12b_heavy_continuous",
                "block": "F",
                "kind": "ollama_load",
                "model": PRIMARY_MODEL,
                "num_ctx": PRIMARY_CTX,
                "interval_s": 0,
                "max_tokens": 400,
                "duration_s": 1200,
            },
            {
                "name": "F4_llm_20b_heavy_continuous",
                "block": "F",
                "kind": "ollama_load",
                "model": "gpt-oss:20b",
                "num_ctx": 8192,
                "interval_s": 0,
                "max_tokens": 300,
                "duration_s": 1200,
            },
            {
                "name": "F5_llm_27b_cpu_gpu_spill",
                "block": "F",
                "kind": "ollama_load",
                "model": "qwen3.8:27b",
                "num_ctx": 8192,
                "interval_s": 0,
                "max_tokens": 200,
                "duration_s": 900,
            },
            {
                "name": "F6_llm_12b_light_heartbeat",
                "block": "F",
                "kind": "ollama_load",
                "model": PRIMARY_MODEL,
                "num_ctx": PRIMARY_CTX,
                "interval_s": 180,
                "max_tokens": 150,
                "duration_s": 900,
            },
            {
                "name": "G1_combined_cpu50_gpu100",
                "block": "G",
                "kind": "combined_cpu_gpu",
                "workers": 8,
                "duty": 1.00,
                "duration_s": 480,
            },
            {
                "name": "G2_post_cooldown_restore",
                "block": "G",
                "kind": "restore_cooldown",
                "duration_s": 420,
            },
        ])
        return phases

    if mode == "smoke":
        return [
            {"name": "S1_vram_idle_50", "block": "B", "kind": "vram_idle", "fraction": 0.50, "duration_s": 20},
            {"name": "S2_vram_idle_99", "block": "B", "kind": "vram_idle", "fraction": 0.99, "duration_s": 20},
            {"name": "S3_vram_active_50", "block": "C", "kind": "vram_active", "fraction": 0.50, "duration_s": 25},
            {"name": "S4_gpu_duty_50", "block": "D", "kind": "gpu_duty", "duty": 0.50, "duration_s": 25},
            {"name": "S5_gpu_duty_100", "block": "D", "kind": "gpu_duty", "duty": 1.00, "duration_s": 25},
            {"name": "S6_cpu_stress_8", "block": "E", "kind": "cpu_stress", "workers": 8, "duration_s": 20},
            {
                "name": "S7_llm_4b_smoke",
                "block": "F",
                "kind": "ollama_load",
                "model": "qwen3.5:4b",
                "num_ctx": 8192,
                "interval_s": 0,
                "max_tokens": 128,
                "duration_s": 35,
            },
        ]

    raise ValueError(f"Unknown mode: {mode!r}")


def _run_cmd(cmd: list[str], check: bool = False) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, capture_output=True, text=True, check=check)


def _http_json(method: str, path: str, payload: dict | None = None, timeout: float = 60.0) -> dict:
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    req = urllib.request.Request(
        f"{OLLAMA_URL}{path}",
        data=data,
        headers={"Content-Type": "application/json"} if data else {},
        method=method,
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def pause_ollama_timer() -> None:
    PAUSE_FILE.parent.mkdir(parents=True, exist_ok=True)
    PAUSE_FILE.write_text("paused by power load campaign\n", encoding="utf-8")
    _run_cmd(["systemctl", "stop", "ollama-keep-primary.timer"])


def stop_ollama() -> None:
    _run_cmd(["systemctl", "stop", "ollama-rain-model-lab.service"])
    deadline = time.monotonic() + 20.0
    while time.monotonic() < deadline:
        res = _run_cmd(["systemctl", "is-active", "ollama-rain-model-lab.service"])
        if res.stdout.strip() != "active":
            break
        time.sleep(0.5)
    time.sleep(2.0)


def start_ollama() -> None:
    _run_cmd(["systemctl", "start", "ollama-rain-model-lab.service"])
    deadline = time.monotonic() + 30.0
    while time.monotonic() < deadline:
        try:
            _http_json("GET", "/api/tags", timeout=3.0)
            return
        except (OSError, ValueError):
            time.sleep(0.5)


def unload_all_models() -> None:
    try:
        loaded = _http_json("GET", "/api/ps", timeout=5.0).get("models", [])
    except (OSError, ValueError):
        return
    for item in loaded:
        name = item.get("name")
        if name:
            try:
                _http_json(
                    "POST",
                    "/api/generate",
                    {"model": name, "prompt": "", "keep_alive": 0},
                    timeout=30.0,
                )
            except (OSError, ValueError):
                pass
    time.sleep(2.0)


def load_model(model: str, num_ctx: int) -> None:
    _http_json(
        "POST",
        "/api/generate",
        {
            "model": model,
            "prompt": "",
            "keep_alive": -1,
            "options": {"num_ctx": num_ctx},
        },
        timeout=600.0,
    )


def restore_ollama() -> None:
    try:
        if PAUSE_FILE.exists():
            PAUSE_FILE.unlink()
    except OSError:
        pass
    start_ollama()
    try:
        loaded = _http_json("GET", "/api/ps", timeout=5.0).get("models", [])
        if not any(m.get("name") == PRIMARY_MODEL for m in loaded):
            unload_all_models()
            load_model(PRIMARY_MODEL, PRIMARY_CTX)
    except (OSError, ValueError) as exc:
        print(f"restore_ollama model reload warning: {exc}", flush=True)
        _run_cmd(["systemctl", "start", "ollama-keep-primary.service"])
    _run_cmd(["systemctl", "start", "ollama-keep-primary.timer"])


def _sleep_monitored(
    seconds: float,
    stop: list[bool],
    nvml: gpu_load.NvmlTempReader,
    check_thermal: bool = True,
) -> dict:
    t0 = time.monotonic()
    watchdog = gpu_load.ThermalWatchdog() if check_thermal else None
    max_gpu: float | None = None
    max_cpu: float | None = None
    aborted: str | None = None
    while not stop and (time.monotonic() - t0) < seconds:
        gt = nvml.gpu_temp_c()
        ct = gpu_load.read_cpu_temp_c()
        if gt is not None and (max_gpu is None or gt > max_gpu):
            max_gpu = gt
        if ct is not None and (max_cpu is None or ct > max_cpu):
            max_cpu = ct
        if watchdog is not None:
            reason = watchdog.update(time.monotonic(), gt, ct)
            if reason:
                aborted = reason
                break
        remaining = seconds - (time.monotonic() - t0)
        time.sleep(min(5.0, max(0.0, remaining)))
    if stop and not aborted:
        aborted = "stopped"
    return {"max_gpu_temp": max_gpu, "max_cpu_temp": max_cpu, "aborted_reason": aborted}


def _run_gpu_helper(args: list[str], stop: list[bool]) -> dict:
    proc = subprocess.Popen(
        [sys.executable, str(GPU_LOAD_SCRIPT), *args],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    try:
        while proc.poll() is None:
            if stop:
                proc.terminate()
                break
            time.sleep(0.5)
        out, err = proc.communicate(timeout=30)
    except subprocess.TimeoutExpired:
        proc.kill()
        out, err = proc.communicate()
        return {"aborted_reason": "helper_timeout", "stderr": err[-500:]}
    lines = [ln.strip() for ln in (out or "").splitlines() if ln.strip()]
    if not lines:
        return {"aborted_reason": f"helper_no_output_rc_{proc.returncode}", "stderr": (err or "")[-500:]}
    try:
        return json.loads(lines[-1])
    except ValueError:
        return {"aborted_reason": f"helper_bad_json_rc_{proc.returncode}", "stdout": lines[-1][:300]}


def _run_cpu_stress(workers: int, seconds: float, stop: list[bool], nvml: gpu_load.NvmlTempReader) -> dict:
    proc = subprocess.Popen(
        ["stress-ng", "--cpu", str(workers), "--timeout", f"{int(seconds)}s", "--quiet"],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
        text=True,
    )
    t0 = time.monotonic()
    watchdog = gpu_load.ThermalWatchdog()
    max_gpu: float | None = None
    max_cpu: float | None = None
    aborted: str | None = None
    try:
        while proc.poll() is None and not stop and (time.monotonic() - t0) < seconds + 5:
            gt = nvml.gpu_temp_c()
            ct = gpu_load.read_cpu_temp_c()
            if gt is not None and (max_gpu is None or gt > max_gpu):
                max_gpu = gt
            if ct is not None and (max_cpu is None or ct > max_cpu):
                max_cpu = ct
            reason = watchdog.update(time.monotonic(), gt, ct)
            if reason:
                aborted = reason
                proc.terminate()
                break
            time.sleep(2.0)
        if stop and proc.poll() is None:
            proc.terminate()
            aborted = "stopped"
        try:
            _, err = proc.communicate(timeout=15)
        except subprocess.TimeoutExpired:
            proc.kill()
            _, err = proc.communicate()
    except Exception as exc:
        if proc.poll() is None:
            proc.kill()
        return {"aborted_reason": f"stress_error:{exc}"}
    if aborted is None and proc.returncode not in (0, None):
        aborted = f"stress_rc_{proc.returncode}:{(err or '')[-200:]}"
    return {"max_gpu_temp": max_gpu, "max_cpu_temp": max_cpu, "aborted_reason": aborted}


def _run_combined(
    workers: int,
    duty: float,
    seconds: float,
    stop: list[bool],
) -> dict:
    cpu_proc = subprocess.Popen(
        ["stress-ng", "--cpu", str(workers), "--timeout", f"{int(seconds)}s", "--quiet"],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    try:
        res = _run_gpu_helper(["gpu-duty", "--duty", str(duty), "--seconds", str(seconds)], stop)
    finally:
        if cpu_proc.poll() is None:
            cpu_proc.terminate()
            try:
                cpu_proc.wait(timeout=15)
            except subprocess.TimeoutExpired:
                cpu_proc.kill()
                cpu_proc.wait(timeout=5)
    return res


class _ThermalMonitor:
    """Poll GPU/CPU temperatures on a background thread and trigger on_abort on trip."""

    def __init__(
        self,
        nvml,
        on_abort=None,
        interval_s: float = 5.0,
        gpu_limit_c: float = gpu_load.GPU_TEMP_LIMIT_C,
        cpu_limit_c: float = gpu_load.CPU_TEMP_LIMIT_C,
        hold_s: float = gpu_load.WATCHDOG_HOLD_S,
        read_cpu_temp=gpu_load.read_cpu_temp_c,
    ) -> None:
        self._nvml = nvml
        self._on_abort = on_abort
        self._interval_s = interval_s
        self._read_cpu_temp = read_cpu_temp
        self._watchdog = gpu_load.ThermalWatchdog(
            gpu_limit_c=gpu_limit_c, cpu_limit_c=cpu_limit_c, hold_s=hold_s
        )
        self._stop_evt = threading.Event()
        self._lock = threading.Lock()
        self._thread: threading.Thread | None = None
        self.max_gpu_temp: float | None = None
        self.max_cpu_temp: float | None = None
        self.aborted_reason: str | None = None

    def start(self) -> None:
        self._thread = threading.Thread(target=self._loop, daemon=True)
        self._thread.start()

    def _loop(self) -> None:
        while not self._stop_evt.is_set():
            gt = self._nvml.gpu_temp_c()
            ct = self._read_cpu_temp()
            with self._lock:
                if gt is not None and (self.max_gpu_temp is None or gt > self.max_gpu_temp):
                    self.max_gpu_temp = gt
                if ct is not None and (self.max_cpu_temp is None or ct > self.max_cpu_temp):
                    self.max_cpu_temp = ct
            reason = self._watchdog.update(time.monotonic(), gt, ct)
            if reason:
                with self._lock:
                    self.aborted_reason = reason
                if self._on_abort is not None:
                    try:
                        self._on_abort()
                    except Exception as exc:
                        print(f"thermal monitor on_abort warning: {exc}", flush=True)
                break
            self._stop_evt.wait(self._interval_s)

    def stop(self) -> None:
        self._stop_evt.set()
        if self._thread is not None and self._thread is not threading.current_thread():
            self._thread.join(timeout=10.0)


def _run_ollama_load(phase: dict, stop: list[bool], nvml: gpu_load.NvmlTempReader) -> dict:
    model = phase["model"]
    num_ctx = phase["num_ctx"]
    interval_s = float(phase.get("interval_s", 0))
    max_tokens = int(phase.get("max_tokens", 200))
    duration_s = float(phase["duration_s"])

    start_ollama()
    monitor = _ThermalMonitor(nvml, on_abort=stop_ollama, interval_s=5.0)
    monitor.start()

    requests = 0
    errors = 0
    workload_start_ts: int | None = None
    workload_end_ts: int | None = None
    aborted: str | None = None

    try:
        unload_all_models()
        try:
            load_model(model, num_ctx)
        except (OSError, ValueError) as exc:
            if monitor.aborted_reason:
                aborted = monitor.aborted_reason
            else:
                aborted = f"model_load_error:{exc}"
        else:
            if monitor.aborted_reason:
                aborted = monitor.aborted_reason
            else:
                t0 = time.monotonic()
                workload_start_ts = int(time.time())
                while not stop and not monitor.aborted_reason and (time.monotonic() - t0) < duration_s:
                    req_t0 = time.monotonic()
                    prompt = SAMPLE_PROMPTS[requests % len(SAMPLE_PROMPTS)]
                    try:
                        _http_json(
                            "POST",
                            "/api/generate",
                            {
                                "model": model,
                                "prompt": prompt,
                                "stream": False,
                                "keep_alive": -1,
                                "options": {
                                    "num_ctx": num_ctx,
                                    "num_predict": max_tokens,
                                    "temperature": 0.2,
                                },
                            },
                            timeout=300.0,
                        )
                        requests += 1
                    except (OSError, ValueError) as exc:
                        if monitor.aborted_reason:
                            break
                        errors += 1
                        print(f"ollama request error ({model}): {exc}", flush=True)
                        time.sleep(2.0)

                    if monitor.aborted_reason:
                        break

                    if interval_s > 0 and not stop:
                        next_at = req_t0 + interval_s
                        deadline = min(next_at, t0 + duration_s)
                        while not stop and not monitor.aborted_reason and time.monotonic() < deadline:
                            time.sleep(min(2.0, max(0.0, deadline - time.monotonic())))
                workload_end_ts = int(time.time())
    finally:
        monitor.stop()
        if not monitor.aborted_reason:
            unload_all_models()

    if aborted is None:
        aborted = monitor.aborted_reason
    if aborted is None and stop:
        aborted = "stopped"
    elif aborted is None and requests == 0:
        aborted = f"no_successful_requests(errors={errors})"

    out = {
        "max_gpu_temp": monitor.max_gpu_temp,
        "max_cpu_temp": monitor.max_cpu_temp,
        "aborted_reason": aborted,
        "requests": requests,
        "errors": errors,
    }
    if workload_start_ts is not None:
        out["start_ts"] = workload_start_ts
        out["end_ts"] = workload_end_ts if workload_end_ts is not None else int(time.time())
    return out


def _update_latest_symlink(out_dir: Path) -> None:
    if out_dir.parent.name == "campaigns":
        latest = out_dir.parent / "latest"
        try:
            if latest.is_symlink() or latest.exists():
                latest.unlink()
            latest.symlink_to(out_dir.name)
        except OSError:
            pass


def _write_reports(out_dir: Path, phases_path: Path, db_path: str, settle_s: float) -> None:
    phases = load_report.load_phases(phases_path)
    if not phases:
        return
    db = load_report.open_readonly(db_path)
    try:
        report = load_report.build_report(
            phases,
            db,
            price=load_report.DEFAULT_PRICE,
            alt_price=load_report.DEFAULT_ALT_PRICE,
            settle_s=settle_s,
        )
    finally:
        db.close()
    (out_dir / "report.json").write_text(json.dumps(report, indent=2, allow_nan=False), encoding="utf-8")
    (out_dir / "report.md").write_text(load_report.render_markdown(report), encoding="utf-8")


def run_campaign(mode: str, out_dir: Path, db_path: str) -> int:
    stop: list[bool] = []
    signal.signal(signal.SIGTERM, lambda *_: stop.append(True))
    signal.signal(signal.SIGINT, lambda *_: stop.append(True))

    out_dir.mkdir(parents=True, exist_ok=True)
    phases_path = out_dir / "phases.jsonl"
    if phases_path.exists():
        phases_path.unlink()
    schedule = build_schedule(mode)
    settle_s = 60.0 if mode == "full" else 5.0
    abort_cooldown_s = 300.0 if mode == "full" else 20.0
    meta = {
        "mode": mode,
        "started_ts": int(time.time()),
        "total_planned_s": sum(p["duration_s"] for p in schedule),
        "phase_count": len(schedule),
        "settle_s": settle_s,
    }
    (out_dir / "meta.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
    _update_latest_symlink(out_dir)

    nvml = gpu_load.NvmlTempReader()
    ollama_stopped = False
    skipped_blocks: set[str] = set()

    print(f"Starting campaign mode={mode} phases={len(schedule)} out_dir={out_dir}", flush=True)
    pause_ollama_timer()

    try:
        with phases_path.open("a", encoding="utf-8") as fh:
            for phase in schedule:
                if stop:
                    break
                name = phase["name"]
                block = phase["block"]
                kind = phase["kind"]
                dur = float(phase["duration_s"])

                if block in skipped_blocks and kind != "cooldown":
                    rec = {
                        **phase,
                        "start_ts": int(time.time()),
                        "end_ts": int(time.time()),
                        "status": "skipped_thermal",
                        "aborted_reason": f"block_{block}_thermal_abort",
                    }
                    fh.write(json.dumps(rec) + "\n")
                    fh.flush()
                    os.fsync(fh.fileno())
                    print(f"[{name}] skipped (thermal block {block})", flush=True)
                    continue

                print(f"[{name}] start kind={kind} duration={int(dur)}s", flush=True)
                start_ts = int(time.time())
                result: dict = {}

                if kind in ("idle_no_ollama", "vram_idle", "vram_active", "gpu_duty", "cpu_stress", "combined_cpu_gpu", "cooldown"):
                    if not ollama_stopped:
                        stop_ollama()
                        ollama_stopped = True
                if kind == "idle_no_ollama":
                    result = _sleep_monitored(dur, stop, nvml, check_thermal=True)
                elif kind == "cooldown":
                    result = _sleep_monitored(dur, stop, nvml, check_thermal=False)
                elif kind == "idle_ollama":
                    start_ollama()
                    ollama_stopped = False
                    unload_all_models()
                    load_model(phase["model"], phase["num_ctx"])
                    start_ts = int(time.time())
                    result = _sleep_monitored(dur, stop, nvml)
                elif kind == "vram_idle":
                    result = _run_gpu_helper(
                        ["vram-idle", "--fraction", str(phase["fraction"]), "--seconds", str(dur)],
                        stop,
                    )
                elif kind == "vram_active":
                    result = _run_gpu_helper(
                        ["vram-active", "--fraction", str(phase["fraction"]), "--seconds", str(dur)],
                        stop,
                    )
                elif kind == "gpu_duty":
                    result = _run_gpu_helper(
                        ["gpu-duty", "--duty", str(phase["duty"]), "--seconds", str(dur)],
                        stop,
                    )
                elif kind == "cpu_stress":
                    result = _run_cpu_stress(int(phase["workers"]), dur, stop, nvml)
                elif kind == "combined_cpu_gpu":
                    result = _run_combined(int(phase["workers"]), float(phase["duty"]), dur, stop)
                elif kind == "ollama_load":
                    ollama_stopped = False
                    result = _run_ollama_load(phase, stop, nvml)
                elif kind == "restore_cooldown":
                    restore_ollama()
                    ollama_stopped = False
                    result = _sleep_monitored(dur, stop, nvml, check_thermal=False)
                else:
                    result = {"aborted_reason": f"unknown_kind:{kind}"}

                end_ts = int(time.time())
                rec_start = result.pop("start_ts", start_ts)
                rec_end = result.pop("end_ts", end_ts)
                aborted_reason = result.get("aborted_reason")
                if aborted_reason and "thermal_abort" in str(aborted_reason):
                    status = "thermal_abort"
                    skipped_blocks.add(block)
                    if kind == "ollama_load":
                        ollama_stopped = True
                elif aborted_reason == "stopped":
                    status = "stopped"
                elif aborted_reason:
                    status = "error"
                else:
                    status = "ok"

                rec = {**phase, **result, "start_ts": rec_start, "end_ts": rec_end, "status": status}
                fh.write(json.dumps(rec) + "\n")
                fh.flush()
                os.fsync(fh.fileno())
                print(
                    f"[{name}] done status={status} elapsed={end_ts - start_ts}s "
                    f"reason={aborted_reason or '-'}",
                    flush=True,
                )

                if status == "thermal_abort" and not stop:
                    print(f"[{name}] thermal cooldown {int(abort_cooldown_s)}s", flush=True)
                    _sleep_monitored(abort_cooldown_s, stop, nvml, check_thermal=False)
                    if not stop:
                        post_gpu = nvml.gpu_temp_c()
                        post_cpu = gpu_load.read_cpu_temp_c()
                        if (post_gpu is not None and post_gpu >= gpu_load.GPU_TEMP_LIMIT_C) or (
                            post_cpu is not None and post_cpu >= gpu_load.CPU_TEMP_LIMIT_C
                        ):
                            print(
                                f"[{name}] still overheated after cooldown "
                                f"(gpu={post_gpu}C cpu={post_cpu}C); stopping campaign safely",
                                flush=True,
                            )
                            break
    finally:
        print("Restoring Ollama and ollama-keep-primary.timer...", flush=True)
        restore_ollama()

    meta["finished_ts"] = int(time.time())
    meta["stopped_early"] = bool(stop)
    (out_dir / "meta.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")

    try:
        _write_reports(out_dir, phases_path, db_path, settle_s)
        print(f"Reports written to {out_dir}/report.md and report.json", flush=True)
    except Exception as exc:
        print(f"Report generation failed: {exc}", flush=True)
        return 1

    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=("smoke", "full"), required=True)
    parser.add_argument("--out-dir", type=Path, required=True)
    parser.add_argument("--db", default=pl.DB)
    args = parser.parse_args(argv)
    return run_campaign(args.mode, args.out_dir, args.db)


if __name__ == "__main__":
    raise SystemExit(main())
