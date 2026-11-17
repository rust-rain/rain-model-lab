#!/usr/bin/env python3
"""Supervising session wrapper around runner.py for local Ollama benchmarks."""
import argparse
import datetime as dt
import hashlib
import json
from pathlib import Path
import re
import statistics
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

HERE = Path(__file__).resolve().parent
LOCAL_HOSTS = {"127.0.0.1", "localhost", "::1"}


def validate_local_url(url):
    parsed = urllib.parse.urlparse(url)
    if parsed.scheme not in ("http", "https") or parsed.hostname not in LOCAL_HOSTS:
        raise ValueError(f"Only localhost Ollama endpoints are permitted by default: {url}")
    return url.rstrip("/")


def api_json(base_url, path, payload=None, timeout=15.0):
    headers = {"Content-Type": "application/json"}
    data = None if payload is None else json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(
        base_url + path, data=data, headers=headers,
        method="GET" if payload is None else "POST")
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        raw = resp.read().decode("utf-8")
        return json.loads(raw) if raw.strip() else {}


def query_nvidia_smi(timeout=5.0):
    cmd = [
        "nvidia-smi",
        "--query-gpu=name,driver_version,memory.used,memory.total,utilization.gpu",
        "--format=csv,noheader,nounits",
    ]
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, check=False)
    except (FileNotFoundError, subprocess.SubprocessError, OSError) as exc:
        return {"status": "unknown", "ready": False, "error": str(exc),
                "vram_used_mib": None, "vram_total_mib": None, "gpu_util_pct": None}
    if proc.returncode != 0 or not proc.stdout.strip():
        err = (proc.stderr or proc.stdout or f"exit {proc.returncode}").strip()
        return {"status": "unknown", "ready": False, "error": err,
                "vram_used_mib": None, "vram_total_mib": None, "gpu_util_pct": None}
    try:
        line = proc.stdout.strip().splitlines()[0]
        parts = [p.strip() for p in line.split(",")]
        return {
            "status": "ok", "ready": True, "gpu_name": parts[0], "driver_version": parts[1],
            "vram_used_mib": float(parts[2]), "vram_total_mib": float(parts[3]),
            "gpu_util_pct": float(parts[4]),
        }
    except (ValueError, IndexError) as exc:
        return {"status": "unknown", "ready": False, "error": f"parse error: {exc}",
                "vram_used_mib": None, "vram_total_mib": None, "gpu_util_pct": None}


def read_meminfo(meminfo_path=Path("/proc/meminfo")):
    try:
        fields = {}
        for line in meminfo_path.read_text(encoding="utf-8").splitlines():
            if ":" in line:
                k, v = line.split(":", 1)
                fields[k.strip()] = int(v.strip().split()[0])
        total_kb = fields["MemTotal"]
        avail_kb = fields["MemAvailable"] if "MemAvailable" in fields else fields["MemFree"]
        return {
            "status": "ok",
            "mem_total_mib": round(total_kb / 1024.0, 2),
            "mem_available_mib": round(avail_kb / 1024.0, 2),
            "mem_used_mib": round((total_kb - avail_kb) / 1024.0, 2),
        }
    except (OSError, ValueError, KeyError) as exc:
        return {"status": "unknown", "error": str(exc),
                "mem_total_mib": None, "mem_available_mib": None, "mem_used_mib": None}


def classify_ps_placement(ps_payload):
    models = ps_payload.get("models") if isinstance(ps_payload, dict) else None
    if not isinstance(models, list):
        return {"status": "unknown", "placement": "unknown",
                "size_bytes": None, "size_vram_bytes": None, "models": []}
    if not models:
        return {"status": "ok", "placement": "unloaded_or_idle",
                "size_bytes": 0, "size_vram_bytes": 0, "models": []}
    if len(models) != 1:
        return {"status": "unknown", "placement": "unknown",
                "error": "Multiple resident models; sequential placement cannot be attributed",
                "size_bytes": None, "size_vram_bytes": None,
                "models": [m.get('model') or m.get('name') for m in models]}
    entry = models[0]
    size = entry.get("size")
    size_vram = entry.get("size_vram")
    if not isinstance(size, int) or not isinstance(size_vram, int) or size <= 0:
        placement = "unknown"
    elif size_vram >= size:
        placement = "full_gpu"
    elif size_vram > 0:
        placement = "partial_gpu_offload"
    else:
        placement = "cpu_only"
    return {
        "status": "ok", "placement": placement, "size_bytes": size,
        "size_vram_bytes": size_vram,
        "models": [m.get("model") or m.get("name") for m in models],
    }


def sample_once(base_url, meminfo_path=Path("/proc/meminfo")):
    gpu = query_nvidia_smi()
    mem = read_meminfo(meminfo_path)
    try:
        ps_raw = api_json(base_url, "/api/ps", timeout=5.0)
        ps = classify_ps_placement(ps_raw)
    except Exception as exc:
        ps = {"status": "unknown", "placement": "unknown", "error": str(exc),
              "size_bytes": None, "size_vram_bytes": None, "models": []}
    return {"timestamp": dt.datetime.now().astimezone().isoformat(),
            "nvidia_smi": gpu, "meminfo": mem, "ollama_ps": ps}


def summarize_telemetry(samples, sample_interval):
    vram_vals = [s["nvidia_smi"]["vram_used_mib"] for s in samples
                 if s.get("nvidia_smi", {}).get("vram_used_mib") is not None]
    util_vals = [s["nvidia_smi"]["gpu_util_pct"] for s in samples
                 if s.get("nvidia_smi", {}).get("gpu_util_pct") is not None]
    ram_vals = [s["meminfo"]["mem_used_mib"] for s in samples
                if s.get("meminfo", {}).get("mem_used_mib") is not None]
    ps_vram_vals = [s["ollama_ps"]["size_vram_bytes"] for s in samples
                    if s.get("ollama_ps", {}).get("size_vram_bytes") not in (None, 0)
                    or s.get("ollama_ps", {}).get("placement") == "cpu_only"]
    active_placements = [
        s["ollama_ps"]["placement"] for s in samples
        if s.get("ollama_ps", {}).get("placement") in ("full_gpu", "partial_gpu_offload", "cpu_only")
    ]
    if not active_placements:
        observed_placement = "unknown"
    elif len(set(active_placements)) == 1:
        observed_placement = active_placements[0]
    elif "partial_gpu_offload" in active_placements or (
        "full_gpu" in active_placements and "cpu_only" in active_placements
    ):
        observed_placement = "partial_gpu_offload"
    else:
        observed_placement = active_placements[-1]
    return {
        "sample_interval_s": sample_interval,
        "sample_count": len(samples),
        "sampled_peak_vram_mib": max(vram_vals) if vram_vals else None,
        "sampled_peak_gpu_util_pct": max(util_vals) if util_vals else None,
        "sampled_peak_ram_used_mib": max(ram_vals) if ram_vals else None,
        "sampled_peak_ollama_vram_bytes": max(ps_vram_vals) if ps_vram_vals else None,
        "observed_gpu_placement": observed_placement,
        "sampling_error_counts": {
            "nvidia_smi": sum(s.get("nvidia_smi", {}).get("status") != "ok" for s in samples),
            "meminfo": sum(s.get("meminfo", {}).get("status") != "ok" for s in samples),
            "ollama_ps": sum(s.get("ollama_ps", {}).get("status") != "ok" for s in samples),
        },
        "peak_caveat": "Sampled peaks at stated interval; not exact continuous memory maxima.",
    }


def preflight(base_url, models, allow_cpu=False):
    base_url = validate_local_url(base_url)
    gpu = query_nvidia_smi()
    if not gpu["ready"] and not allow_cpu:
        raise RuntimeError(f"GPU preflight failed (nvidia-smi unavailable/unready): {gpu.get('error')}")
    version = api_json(base_url, "/api/version")
    tags_payload = api_json(base_url, "/api/tags")
    ps_payload = api_json(base_url, "/api/ps")
    tag_map = {}
    for entry in tags_payload.get("models", []):
        for key in (entry.get("name"), entry.get("model")):
            if key:
                tag_map[key] = entry
                if key.endswith(":latest"):
                    tag_map.setdefault(key[:-7], entry)
    pinned_models = {}
    for model in models:
        if model not in tag_map:
            raise RuntimeError(f"Model {model!r} not found in /api/tags")
        tag_entry = tag_map[model]
        show_info = api_json(base_url, "/api/show", payload={"model": model})
        details = show_info.get("details") or tag_entry.get("details") or {}
        digest = tag_entry.get("digest") or show_info.get("digest")
        quantization = details.get("quantization_level")
        if not digest or not quantization:
            raise RuntimeError(f"Could not pin digest/quantization for {model!r}")
        pinned_models[model] = {
            "requested_tag": model,
            "resolved_name": tag_entry.get("name") or model,
            "digest": digest,
            "quantization_level": quantization,
            "family": details.get("family"),
            "parameter_size": details.get("parameter_size"),
            "size_bytes": tag_entry.get("size"),
            "default_parameters": show_info.get('parameters'),
            "capabilities": show_info.get('capabilities'),
            "model_info": show_info.get('model_info'),
            "template_sha256": hashlib.sha256(show_info.get('template', '').encode()).hexdigest(),
        }
    return {
        "checked_at": dt.datetime.now().astimezone().isoformat(),
        "execution_mode": "cpu_experiment" if allow_cpu else "gpu_required",
        "allow_cpu": bool(allow_cpu),
        "gpu_preflight": gpu,
        "ollama_version": version.get("version"),
        "initial_ps": classify_ps_placement(ps_payload),
        "pinned_models": pinned_models,
    }


def unload_models(base_url, extra_models=(), retries=6, poll_delay=0.25):
    ps_payload = api_json(base_url, "/api/ps")
    loaded = [m.get("model") or m.get("name") for m in ps_payload.get("models", [])
              if m.get("model") or m.get("name")]
    targets = list(dict.fromkeys([*loaded, *extra_models]))
    unloaded_requests = []
    for target in targets:
        api_json(base_url, "/api/generate", payload={"model": target, "keep_alive": 0})
        unloaded_requests.append(target)
    for attempt in range(retries):
        ps_after = api_json(base_url, "/api/ps")
        remaining = [m.get("model") or m.get("name") for m in ps_after.get("models", [])]
        if not remaining:
            return {"verified_unloaded": True, "unloaded_models": unloaded_requests, "remaining": []}
        if attempt + 1 < retries and poll_delay > 0:
            time.sleep(poll_delay)
    raise RuntimeError(f"Failed to verify models unloaded via /api/ps; still loaded: {remaining}")


def _median_and_count(rows, key):
    vals = [r[key] for r in rows if isinstance(r.get(key), (int, float)) and not isinstance(r.get(key), bool)]
    return (statistics.median(vals) if vals else None), len(vals)


def summarize_model_run(cases_data, repetitions, jsonl_path, returncode, timed_out, telemetry_summary):
    cases = cases_data["cases"]
    case_categories = {c["id"]: c.get("category", "uncategorized") for c in cases}
    expected_warmup = 1
    expected_measured = len(cases) * repetitions
    expected_total_schedule = expected_warmup + expected_measured
    warmup_rows, measured_rows, corrupt_lines = [], [], 0
    if jsonl_path.exists():
        for raw_line in jsonl_path.read_text(encoding="utf-8", errors="replace").splitlines():
            if not raw_line.strip():
                continue
            try:
                row = json.loads(raw_line)
            except json.JSONDecodeError:
                corrupt_lines += 1
                continue
            if row.get("type") != "outcome":
                continue
            if row.get("warmup") is True or row.get("repetition") == -1:
                warmup_rows.append(row)
            else:
                measured_rows.append(row)
    by_slot = {}
    expected_slots = {(rep, case['id']) for rep in range(repetitions) for case in cases}
    unexpected_rows, duplicate_rows = 0, 0
    for row in measured_rows:
        slot = (row.get("repetition"), row.get("case_id"))
        if type(slot[0]) is not int or slot not in expected_slots:
            unexpected_rows += 1
        elif slot in by_slot:
            duplicate_rows += 1
        else:
            by_slot[slot] = row
    strict_passed = 0
    manual_review_cases = []
    categories = {}
    for case in cases:
        cat = case_categories[case["id"]]
        categories.setdefault(cat, {
            "expected_trials": 0, "recorded_trials": 0, "strict_passed": 0,
            "failed_or_missing": 0, "manual_review_pending": 0,
        })
    for rep in range(repetitions):
        for case in cases:
            cid = case["id"]
            cat = case_categories[cid]
            cat_entry = categories[cat]
            cat_entry["expected_trials"] += 1
            row = by_slot.get((rep, cid))
            if row is not None:
                cat_entry["recorded_trials"] += 1
                if row.get("pass") is True:
                    strict_passed += 1
                    cat_entry["strict_passed"] += 1
                else:
                    cat_entry["failed_or_missing"] += 1
                    if "answer" in row and "error" not in row:
                        manual_review_cases.append({"repetition": rep, "case_id": cid, "category": cat})
                        cat_entry["manual_review_pending"] += 1
            else:
                cat_entry["failed_or_missing"] += 1
    for cat_entry in categories.values():
        exp = cat_entry["expected_trials"]
        cat_entry["strict_pass_rate"] = cat_entry["strict_passed"] / exp if exp else 0.0
    recorded_measured = len(by_slot)
    missing_or_incomplete = max(0, expected_measured - recorded_measured)
    failed_or_missing_total = expected_measured - strict_passed
    suite_complete = (
        not timed_out and returncode == 0 and corrupt_lines == 0
        and len(warmup_rows) == expected_warmup and recorded_measured == expected_measured
        and unexpected_rows == 0 and duplicate_rows == 0
    )
    measured_unique = list(by_slot.values())
    med_wall, cnt_wall = _median_and_count(measured_unique, "wall_s")
    med_vis, cnt_vis = _median_and_count(measured_unique, "first_visible_answer_s")
    med_prompt_tps, cnt_prompt_tps = _median_and_count(measured_unique, "prompt_tokens_per_s")
    med_gen_tps, cnt_gen_tps = _median_and_count(measured_unique, "native_generated_tokens_per_s")
    return {
        "benchmark_success": suite_complete,
        "suite_complete": suite_complete,
        "returncode": returncode,
        "timed_out": bool(timed_out),
        "corrupt_jsonl_lines": corrupt_lines,
        "unexpected_outcome_rows": unexpected_rows,
        "duplicate_outcome_rows": duplicate_rows,
        "schedule": {
            "expected_total_trials": expected_total_schedule,
            "expected_warmup_trials": expected_warmup,
            "expected_measured_trials": expected_measured,
            "recorded_warmup_trials": len(warmup_rows),
            "recorded_measured_trials": recorded_measured,
            "missing_or_incomplete_measured_trials": missing_or_incomplete,
        },
        "warmup": {
            "excluded_from_measured_summary": True,
            "recorded": len(warmup_rows),
            "passed": sum(1 for r in warmup_rows if r.get("pass") is True),
            "load_duration_ns": warmup_rows[0].get("load_duration") if warmup_rows else None,
            "wall_s": warmup_rows[0].get("wall_s") if warmup_rows else None,
        },
        "strict_format_grade": {
            "passed": strict_passed,
            "failed_or_missing": failed_or_missing_total,
            "denominator_expected_trials": expected_measured,
            "pass_rate": strict_passed / expected_measured if expected_measured else 0.0,
        },
        "manual_semantic_review": {
            "status": "pending_manual_review" if manual_review_cases else "none_pending",
            "pending_count": len(manual_review_cases),
            "pending_trials": manual_review_cases,
        },
        "per_category": categories,
        "medians": {
            "median_wall_s": med_wall,
            "wall_s_sample_count": cnt_wall,
            "median_first_visible_answer_s": med_vis,
            "first_visible_answer_s_sample_count": cnt_vis,
            "median_prompt_tokens_per_s": med_prompt_tps,
            "prompt_tokens_per_s_sample_count": cnt_prompt_tps,
            "median_native_generated_tokens_per_s": med_gen_tps,
            "native_generated_tokens_per_s_sample_count": cnt_gen_tps,
        },
        "telemetry": telemetry_summary,
    }


def create_session_dir(output_dir):
    output_dir = Path(output_dir)
    if (output_dir / "session.json").exists():
        raise FileExistsError(f"Refusing to overwrite existing session in {output_dir}")
    output_dir.mkdir(parents=True, exist_ok=True)
    stamp = dt.datetime.now().astimezone().strftime("%Y-%m-%d-%H-%M-%S-%f")
    session_dir = output_dir / f"session-{stamp}"
    session_dir.mkdir(parents=False, exist_ok=False)
    return session_dir


def run_model_subprocess(cmd, stdout_path, stderr_path, model_timeout, base_url, sample_interval):
    samples = []
    stop_event = threading.Event()

    def sampler():
        while not stop_event.is_set():
            samples.append(sample_once(base_url))
            stop_event.wait(sample_interval)

    samples.append(sample_once(base_url))
    thread = threading.Thread(target=sampler, daemon=True)
    thread.start()
    timed_out = False
    returncode = None
    with stdout_path.open("x", encoding="utf-8") as out_f, stderr_path.open("x", encoding="utf-8") as err_f:
        proc = subprocess.Popen(cmd, stdout=out_f, stderr=err_f, text=True)
        try:
            returncode = proc.wait(timeout=model_timeout)
        except subprocess.TimeoutExpired:
            timed_out = True
            proc.terminate()
            try:
                returncode = proc.wait(timeout=3.0)
            except subprocess.TimeoutExpired:
                proc.kill()
                returncode = proc.wait()
        finally:
            stop_event.set()
            thread.join(timeout=max(2.0, sample_interval * 2))
            samples.append(sample_once(base_url))
    return returncode, timed_out, samples


def parse_models_arg(raw_models):
    models = []
    for item in raw_models or []:
        for part in item.split(","):
            part = part.strip()
            if part and part not in models:
                models.append(part)
    if not models:
        raise ValueError("At least one model must be provided via --models")
    return models


def run_session(args):
    models = parse_models_arg(args.models)
    cases_data = json.loads(Path(args.cases).read_text(encoding="utf-8"))
    if not cases_data.get("cases"):
        raise ValueError("Cases file must contain at least one case")
    session_dir = create_session_dir(args.output_dir)
    session_path = session_dir / "session.json"
    try:
        preflight_info = preflight(args.url, models, allow_cpu=args.allow_cpu)
    except Exception as exc:
        session_path.write_text(json.dumps({'status': 'preflight_failed', 'error': str(exc),
                                           'models': models, 'inference_started': False}, indent=2) + '\n')
        raise
    session_doc = {
        "schema_version": 1,
        "session_id": session_dir.name,
        "created_at": dt.datetime.now().astimezone().isoformat(),
        "execution_mode": preflight_info["execution_mode"],
        "allow_cpu": bool(args.allow_cpu),
        "preflight_only": bool(args.preflight_only),
        "config": {
            "models": models, "url": validate_local_url(args.url),
            "cases_path": str(Path(args.cases).resolve()),
            "dataset_sha256": hashlib.sha256(Path(args.cases).read_bytes()).hexdigest(),
            "repetitions": args.repetitions, "context": args.context,
            "thinking": args.thinking, "max_tokens": args.max_tokens,
            "timeout": args.timeout, "model_timeout": args.model_timeout,
            "sample_interval": args.sample_interval, "seed": args.seed,
        },
        "preflight": preflight_info,
        "model_runs": {},
    }
    if args.preflight_only:
        session_path.write_text(json.dumps(session_doc, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        return session_doc
    previous_models = []
    for index, model in enumerate(models):
        slug = f"{index:02d}-" + re.sub(r"[^A-Za-z0-9_.-]+", "_", model)
        unload_info = unload_models(validate_local_url(args.url), extra_models=previous_models)
        jsonl_path = session_dir / f"{slug}.jsonl"
        stdout_path = session_dir / f"{slug}.stdout.log"
        stderr_path = session_dir / f"{slug}.stderr.log"
        telemetry_path = session_dir / f"{slug}.telemetry.jsonl"
        cmd = [
            sys.executable, str(HERE / "runner.py"),
            "--model", model, "--url", validate_local_url(args.url),
            "--cases", str(args.cases), "--repetitions", str(args.repetitions),
            "--context", str(args.context), "--max-tokens", str(args.max_tokens),
            "--timeout", str(args.timeout), "--seed", str(args.seed),
            "--thinking", args.thinking, "--output", str(jsonl_path),
        ]
        returncode, timed_out, samples = run_model_subprocess(
            cmd, stdout_path, stderr_path, args.model_timeout,
            validate_local_url(args.url), args.sample_interval)
        with telemetry_path.open("x", encoding="utf-8") as tel_f:
            for sample in samples:
                tel_f.write(json.dumps(sample, ensure_ascii=False) + "\n")
        telemetry_summary = summarize_telemetry(samples, args.sample_interval)
        run_summary = summarize_model_run(
            cases_data, args.repetitions, jsonl_path, returncode, timed_out, telemetry_summary)
        run_summary["pinned_model"] = preflight_info["pinned_models"][model]
        run_summary["unload_before_run"] = unload_info
        run_summary["artifacts"] = {
            "runner_jsonl": str(jsonl_path), "stdout_log": str(stdout_path),
            "stderr_log": str(stderr_path), "telemetry_jsonl": str(telemetry_path),
        }
        session_doc["model_runs"][model] = run_summary
        previous_models.append(model)
        session_path.write_text(json.dumps(session_doc, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return session_doc


def build_parser():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--models", nargs="+", required=True)
    parser.add_argument("--url", default="http://127.0.0.1:11434")
    parser.add_argument("--cases", type=Path, default=HERE / "cases.json")
    parser.add_argument("--repetitions", type=int, default=3)
    parser.add_argument("--context", type=int, default=4096)
    parser.add_argument("--thinking", choices=("off", "low", "medium", "high"), default="off")
    parser.add_argument("--max-tokens", type=int, default=1024)
    parser.add_argument("--timeout", type=float, default=180.0)
    parser.add_argument("--model-timeout", type=float, default=900.0)
    parser.add_argument("--output-dir", type=Path, default=HERE / "results" / "sessions")
    parser.add_argument("--sample-interval", type=float, default=1.0)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--allow-cpu", action="store_true")
    parser.add_argument("--preflight-only", action="store_true")
    return parser


def main(argv=None):
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.repetitions < 1:
        parser.error("--repetitions must be at least 1")
    if args.sample_interval <= 0:
        parser.error("--sample-interval must be positive")
    session_doc = run_session(args)
    print(json.dumps(session_doc, indent=2, ensure_ascii=False))
    if not args.preflight_only:
        all_ok = all(r["benchmark_success"] for r in session_doc["model_runs"].values())
        if not all_ok:
            sys.exit(1)


if __name__ == "__main__":
    main()
