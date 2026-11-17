#!/usr/bin/env python3
"""Draft local Ollama smoke benchmark; standard library only; not yet executed."""
import argparse
import datetime as dt
import hashlib
import json
import os
from pathlib import Path
import statistics
import time
import urllib.request

HERE = Path(__file__).resolve().parent


def read_cases(path):
    data = json.loads(path.read_text(encoding="utf-8"))
    cases = data["cases"]
    ids = [case["id"] for case in cases]
    if not cases or len(set(ids)) != len(ids):
        raise ValueError("Cases must be nonempty with unique IDs")
    for case in cases:
        if not isinstance(case["prompt"], str) or "expected" not in case:
            raise ValueError("Each case needs a prompt and expected JSON value")
    return data


def parse_answer(answer):
    text = answer.strip()
    fence = chr(96) * 3
    if text.startswith(fence) and text.endswith(fence):
        text = text.split("\n", 1)[1].rsplit(fence, 1)[0].strip()
    return json.loads(text)


def semantic_json_equal(actual, expected):
    """JSON-value equality; numbers may vary in representation, booleans may not."""
    if isinstance(actual, bool) or isinstance(expected, bool):
        return type(actual) is type(expected) and actual == expected
    if isinstance(actual, (int, float)) and isinstance(expected, (int, float)):
        return actual == expected
    if type(actual) is not type(expected):
        return False
    if isinstance(actual, dict):
        return actual.keys() == expected.keys() and all(
            semantic_json_equal(actual[key], expected[key]) for key in actual)
    if isinstance(actual, list):
        return len(actual) == len(expected) and all(
            semantic_json_equal(left, right) for left, right in zip(actual, expected))
    return actual == expected


def request_model(args, system, prompt):
    payload = {
        "model": args.model,
        "messages": [{"role": "system", "content": system},
                     {"role": "user", "content": prompt}],
        "stream": True, "think": False if args.thinking == "off" else args.thinking,
        "options": {"temperature": 0, "seed": args.seed,
                    "num_ctx": args.context, "num_predict": args.max_tokens},
        "keep_alive": "5m",
    }
    headers = {"Content-Type": "application/json"}
    if os.environ.get("OLLAMA_API_KEY"):
        headers["Authorization"] = "Bearer " + os.environ["OLLAMA_API_KEY"]
    request = urllib.request.Request(
        args.url.rstrip("/") + "/api/chat",
        data=json.dumps(payload).encode("utf-8"), headers=headers, method="POST")
    start = time.perf_counter()
    first_content_s, answer, final, tool_calls = None, [], None, []
    with urllib.request.urlopen(request, timeout=args.timeout) as response:
        for raw in response:
            if not raw.strip():
                continue
            event = json.loads(raw)
            sink = getattr(args, 'event_sink', None)
            if sink is not None:
                sink(event, time.perf_counter() - start)
            if event.get("error"):
                raise RuntimeError(event["error"])
            content = event.get("message", {}).get("content", "")
            tool_calls.extend(event.get('message', {}).get('tool_calls') or [])
            if content:
                if first_content_s is None:
                    first_content_s = time.perf_counter() - start
                answer.append(content)
            if event.get("done"):
                final = event
    if final is None:
        raise RuntimeError("Stream ended without a final done event")
    result = {
        "answer": "".join(answer), "wall_s": time.perf_counter() - start,
        "first_visible_answer_s": first_content_s, "done_reason": final.get("done_reason"),
        'tool_calls': tool_calls,
    }
    for field in ("total_duration", "load_duration", "prompt_eval_count",
                  "prompt_eval_duration", "prompt_eval_cached_count", "eval_count", "eval_duration"):
        result[field] = final.get(field)
    for name, count_key, duration_key in (
        ("prompt_tokens_per_s", "prompt_eval_count", "prompt_eval_duration"),
        ("native_generated_tokens_per_s", "eval_count", "eval_duration"),
    ):
        count, duration = result[count_key], result[duration_key]
        if count_key == "prompt_eval_count" and count is not None:
            count = max(0, count - (result.get("prompt_eval_cached_count") or 0))
        result[name] = count * 1e9 / duration if count is not None and duration else None
    # Native generated tokens may include thinking; not answer-only throughput.
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model")
    parser.add_argument("--url", default="http://127.0.0.1:11434")
    parser.add_argument("--cases", type=Path, default=HERE / "cases.json")
    parser.add_argument("--repetitions", type=int, default=3)
    parser.add_argument("--context", type=int, default=4096)
    parser.add_argument("--max-tokens", type=int, default=1024)
    parser.add_argument("--timeout", type=float, default=180)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--thinking", choices=("off", "low", "medium", "high"), default="off")
    parser.add_argument("--self-check", action="store_true")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    data = read_cases(args.cases)
    if args.self_check:
        for case in data["cases"]:
            encoded = json.dumps(case["expected"], ensure_ascii=False)
            assert parse_answer(encoded) == case["expected"]
        print(json.dumps({"cases": len(data["cases"]), "self_check": "passed"}))
        return
    if not args.model:
        parser.error("--model is required unless --self-check is used")
    if args.repetitions < 1:
        parser.error("--repetitions must be at least one")
    stamp = dt.datetime.now().astimezone().strftime("%Y-%m-%d-%H-%M-%S")
    output = args.output or HERE / "results" / (stamp + "-smoke.jsonl")
    output.parent.mkdir(parents=True, exist_ok=True)
    metadata = {
        "type": "metadata", "created_at": dt.datetime.now().astimezone().isoformat(),
        "model_tag": args.model, "url": args.url, "context": args.context,
        "thinking": args.thinking, "seed": args.seed, "max_tokens": args.max_tokens,
        "dataset_sha256": hashlib.sha256(args.cases.read_bytes()).hexdigest(),
        "warning": "Smoke tests only; capture model digest, GPU telemetry and runtime versions separately.",
    }
    measured = []
    raw_output = output.with_suffix('.events.jsonl')
    metadata['raw_events_path'] = str(raw_output)
    metadata['timeout_kind'] = 'socket timeout; use benchmark_session.py for model wall-clock cap'
    with output.open("x", encoding="utf-8") as handle, raw_output.open('x', encoding='utf-8') as raw_handle:
        handle.write(json.dumps(metadata, ensure_ascii=False) + "\n")
        handle.flush()
        schedule = [(-1, data["cases"][0])]
        schedule.extend((rep, case) for rep in range(args.repetitions) for case in data["cases"])
        for rep, case in schedule:
            row = {"type": "outcome", "case_id": case["id"],
                   "repetition": rep, "warmup": rep == -1}
            started = time.perf_counter()
            def save_event(event, elapsed):
                raw_handle.write(json.dumps({'case_id': case['id'], 'repetition': rep,
                                             'elapsed_s': elapsed, 'event': event},
                                            ensure_ascii=False) + '\n')
                raw_handle.flush()
            args.event_sink = save_event
            try:
                row.update(request_model(args, data["system_prompt"], case["prompt"]))
                try:
                    parsed = parse_answer(row["answer"])
                    row["pass"] = (
                        json.dumps(parsed, sort_keys=True, ensure_ascii=False)
                        == json.dumps(case["expected"], sort_keys=True, ensure_ascii=False))
                    row['semantic_json_match'] = semantic_json_equal(parsed, case['expected'])
                except (ValueError, IndexError, TypeError) as exc:
                    row.update({"pass": False, 'semantic_json_match': False, "parse_error": str(exc)})
            except Exception as exc:
                row.update({"pass": False, 'semantic_json_match': False, "error": str(exc),
                            "wall_s": time.perf_counter() - started})
            handle.write(json.dumps(row, ensure_ascii=False) + "\n")
            handle.flush()
            if rep != -1:
                measured.append(row)
    success = sum(row["pass"] for row in measured)
    print(json.dumps({
        "output": str(output), "trials": len(measured), "passed": success,
        "pass_rate": success / len(measured),
        'semantic_json_matches': sum(row.get('semantic_json_match', False) for row in measured),
        "median_wall_s_all_outcomes": statistics.median(row["wall_s"] for row in measured),
        "errors": sum("error" in row for row in measured),
    }, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
