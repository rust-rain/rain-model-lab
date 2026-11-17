import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

import benchmark_session as bs


SAMPLE_CASES = {
    "schema_version": 1,
    "system_prompt": "Return JSON.",
    "cases": [
        {"id": "c1", "category": "cat-a", "prompt": "p1", "expected": {"a": 1}},
        {"id": "c2", "category": "cat-a", "prompt": "p2", "expected": {"b": 2}},
        {"id": "c3", "category": "cat-b", "prompt": "p3", "expected": {"c": 3}},
    ],
}


class BenchmarkSessionTests(unittest.TestCase):
    def test_unknown_slots_do_not_disguise_missing_trials(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / 'out.jsonl'
            rows = [{'type': 'outcome', 'case_id': 'c1', 'repetition': -1, 'warmup': True}]
            rows += [{'type': 'outcome', 'case_id': str(i), 'repetition': 0, 'pass': True} for i in range(3)]
            p.write_text(''.join(json.dumps(row) + '\n' for row in rows))
            result = bs.summarize_model_run(SAMPLE_CASES, 1, p, 0, False, {})
        self.assertFalse(result['suite_complete'])
        self.assertEqual(result['schedule']['recorded_measured_trials'], 0)
        self.assertEqual(result['schedule']['missing_or_incomplete_measured_trials'], 3)

    def test_missing_available_memory_and_multiple_models_are_unknown(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / 'meminfo'
            p.write_text('MemTotal: 100 kB\n')
            self.assertIsNone(bs.read_meminfo(p)['mem_used_mib'])
        result = bs.classify_ps_placement({'models': [
            {'name': 'a', 'size': 10, 'size_vram': 10},
            {'name': 'b', 'size': 20, 'size_vram': 0}]})
        self.assertEqual(result['placement'], 'unknown')

    def test_missing_or_failed_telemetry_is_not_zero(self):
        with patch("subprocess.run", side_effect=FileNotFoundError("nvidia-smi not found")), \
             patch.object(bs, "api_json", side_effect=OSError("connection refused")):
            sample = bs.sample_once("http://127.0.0.1:11434", meminfo_path=Path("/nonexistent/meminfo"))
        self.assertEqual(sample["nvidia_smi"]["status"], "unknown")
        self.assertIsNone(sample["nvidia_smi"]["vram_used_mib"])
        self.assertIsNone(sample["nvidia_smi"]["gpu_util_pct"])
        self.assertEqual(sample["meminfo"]["status"], "unknown")
        self.assertIsNone(sample["meminfo"]["mem_used_mib"])
        self.assertEqual(sample["ollama_ps"]["status"], "unknown")
        self.assertEqual(sample["ollama_ps"]["placement"], "unknown")
        self.assertIsNone(sample["ollama_ps"]["size_vram_bytes"])

        summary = bs.summarize_telemetry([sample], sample_interval=1.0)
        self.assertIsNone(summary["sampled_peak_vram_mib"])
        self.assertIsNone(summary["sampled_peak_gpu_util_pct"])
        self.assertIsNone(summary["sampled_peak_ram_used_mib"])
        self.assertIsNone(summary["sampled_peak_ollama_vram_bytes"])
        self.assertEqual(summary["observed_gpu_placement"], "unknown")
        self.assertEqual(summary["sampling_error_counts"]["nvidia_smi"], 1)
        self.assertEqual(summary["sampling_error_counts"]["meminfo"], 1)
        self.assertEqual(summary["sampling_error_counts"]["ollama_ps"], 1)

    def test_gpu_placement_classified_from_ps_size_and_vram(self):
        full = bs.classify_ps_placement({"models": [{"model": "m1", "size": 1000, "size_vram": 1000}]})
        part = bs.classify_ps_placement({"models": [{"model": "m1", "size": 1000, "size_vram": 600}]})
        cpu = bs.classify_ps_placement({"models": [{"model": "m1", "size": 1000, "size_vram": 0}]})
        idle = bs.classify_ps_placement({"models": []})
        self.assertEqual(full["placement"], "full_gpu")
        self.assertEqual(part["placement"], "partial_gpu_offload")
        self.assertEqual(cpu["placement"], "cpu_only")
        self.assertEqual(idle["placement"], "unloaded_or_idle")

    def test_summary_excludes_warmup_and_keeps_expected_denominator(self):
        with tempfile.TemporaryDirectory() as tmp:
            jsonl_path = Path(tmp) / "run.jsonl"
            rows = [
                {"type": "metadata", "model_tag": "m1"},
                # Warmup row with extreme latency/wall time that must be excluded from medians
                {"type": "outcome", "case_id": "c1", "repetition": -1, "warmup": True,
                 "pass": True, "wall_s": 999.0, "first_visible_answer_s": 500.0,
                 "load_duration": 4000000000, "prompt_tokens_per_s": 1.0,
                 "native_generated_tokens_per_s": 1.0},
                # Rep 0: c1 passes, c2 fails strict format (has answer -> manual review pending), c3 pass
                {"type": "outcome", "case_id": "c1", "repetition": 0, "warmup": False,
                 "pass": True, "answer": "{\"a\":1}", "wall_s": 2.0,
                 "first_visible_answer_s": 0.4, "prompt_tokens_per_s": 100.0,
                 "native_generated_tokens_per_s": 40.0},
                {"type": "outcome", "case_id": "c2", "repetition": 0, "warmup": False,
                 "pass": False, "answer": "roughly 2", "parse_error": "bad json", "wall_s": 4.0,
                 "first_visible_answer_s": 0.8, "prompt_tokens_per_s": 80.0,
                 "native_generated_tokens_per_s": 30.0},
                {"type": "outcome", "case_id": "c3", "repetition": 0, "warmup": False,
                 "pass": True, "answer": "{\"c\":3}", "wall_s": 6.0,
                 "first_visible_answer_s": 0.6, "prompt_tokens_per_s": 90.0,
                 "native_generated_tokens_per_s": 50.0},
                # Rep 1: only c1 recorded, c2 and c3 missing (incomplete run despite returncode 0)
                {"type": "outcome", "case_id": "c1", "repetition": 1, "warmup": False,
                 "pass": True, "answer": "{\"a\":1}", "wall_s": 8.0,
                 "first_visible_answer_s": None, "prompt_tokens_per_s": None,
                 "native_generated_tokens_per_s": None},
            ]
            jsonl_path.write_text("\n".join(json.dumps(r) for r in rows) + "\n", encoding="utf-8")

            summary = bs.summarize_model_run(
                SAMPLE_CASES, repetitions=2, jsonl_path=jsonl_path,
                returncode=0, timed_out=False, telemetry_summary={})

            # Total expected: 1 warmup + (3 cases * 2 reps = 6 measured) = 7 total
            self.assertEqual(summary["schedule"]["expected_total_trials"], 7)
            self.assertEqual(summary["schedule"]["expected_warmup_trials"], 1)
            self.assertEqual(summary["schedule"]["expected_measured_trials"], 6)
            self.assertEqual(summary["schedule"]["recorded_measured_trials"], 4)
            self.assertEqual(summary["schedule"]["missing_or_incomplete_measured_trials"], 2)

            # Incomplete output must not be called a benchmark success even with returncode 0
            self.assertFalse(summary["suite_complete"])
            self.assertFalse(summary["benchmark_success"])

            # Strict pass denominator is all 6 expected measured trials (3 passed / 6 = 0.5)
            self.assertEqual(summary["strict_format_grade"]["passed"], 3)
            self.assertEqual(summary["strict_format_grade"]["failed_or_missing"], 3)
            self.assertEqual(summary["strict_format_grade"]["denominator_expected_trials"], 6)
            self.assertAlmostEqual(summary["strict_format_grade"]["pass_rate"], 3 / 6)

            # Warmup excluded from medians (wall_s values are [2.0, 4.0, 6.0, 8.0] -> median 5.0)
            self.assertAlmostEqual(summary["medians"]["median_wall_s"], 5.0)
            self.assertEqual(summary["medians"]["wall_s_sample_count"], 4)
            self.assertAlmostEqual(summary["medians"]["median_first_visible_answer_s"], 0.6)
            self.assertEqual(summary["medians"]["first_visible_answer_s_sample_count"], 3)

            # Per-category joins case_id to dataset category and keeps expected denominator
            self.assertEqual(summary["per_category"]["cat-a"]["expected_trials"], 4)
            self.assertEqual(summary["per_category"]["cat-a"]["strict_passed"], 2)
            self.assertEqual(summary["per_category"]["cat-a"]["failed_or_missing"], 2)
            self.assertEqual(summary["per_category"]["cat-b"]["expected_trials"], 2)
            self.assertEqual(summary["per_category"]["cat-b"]["strict_passed"], 1)
            self.assertEqual(summary["per_category"]["cat-b"]["failed_or_missing"], 1)

            # Manual review pending tracked separately from strict-format grade
            self.assertEqual(summary["manual_semantic_review"]["status"], "pending_manual_review")
            self.assertEqual(summary["manual_semantic_review"]["pending_count"], 1)
            self.assertEqual(summary["manual_semantic_review"]["pending_trials"][0]["case_id"], "c2")

    def test_preflight_requires_gpu_by_default_and_labels_cpu_when_allowed(self):
        unready_gpu = {"status": "unknown", "ready": False, "error": "Driver not loaded",
                       "vram_used_mib": None, "vram_total_mib": None, "gpu_util_pct": None}

        def fake_api(base_url, path, payload=None, timeout=15.0):
            if path == "/api/version":
                return {"version": "0.6.0"}
            if path == "/api/tags":
                return {"models": [{"name": "qwen3.5:9b", "digest": "sha256:abc123", "size": 5500000000}]}
            if path == "/api/ps":
                return {"models": []}
            if path == "/api/show":
                return {"details": {"quantization_level": "Q4_K_M", "family": "qwen3", "parameter_size": "9B"}}
            raise AssertionError(f"Unexpected path {path}")

        with patch.object(bs, "query_nvidia_smi", return_value=unready_gpu), \
             patch.object(bs, "api_json", side_effect=fake_api):
            with self.assertRaisesRegex(RuntimeError, "GPU preflight failed"):
                bs.preflight("http://127.0.0.1:11434", ["qwen3.5:9b"], allow_cpu=False)

            info = bs.preflight("http://127.0.0.1:11434", ["qwen3.5:9b"], allow_cpu=True)
            self.assertEqual(info["execution_mode"], "cpu_experiment")
            self.assertTrue(info["allow_cpu"])
            self.assertEqual(info["pinned_models"]["qwen3.5:9b"]["digest"], "sha256:abc123")
            self.assertEqual(info["pinned_models"]["qwen3.5:9b"]["quantization_level"], "Q4_K_M")

        with self.assertRaisesRegex(ValueError, "Only localhost"):
            bs.validate_local_url("http://192.168.1.50:11434")

    def test_unload_models_sends_keep_alive_zero_and_verifies_empty_ps(self):
        calls = []
        ps_states = [
            {"models": [{"model": "old:model", "size": 100, "size_vram": 100}]},
            {"models": []},
        ]

        def fake_api(base_url, path, payload=None, timeout=15.0):
            calls.append((path, payload))
            if path == "/api/ps":
                return ps_states.pop(0)
            if path == "/api/generate":
                self.assertEqual(payload["keep_alive"], 0)
                return {"done": True}
            raise AssertionError(f"Unexpected {path}")

        with patch.object(bs, "api_json", side_effect=fake_api):
            res = bs.unload_models("http://127.0.0.1:11434", poll_delay=0)
        self.assertTrue(res["verified_unloaded"])
        self.assertIn("old:model", res["unloaded_models"])
        self.assertIn(("/api/generate", {"model": "old:model", "keep_alive": 0}), calls)

    def test_subprocess_timeout_retains_partial_results_and_never_overwrites_session(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            cases_file = tmp_path / "cases.json"
            cases_file.write_text(json.dumps(SAMPLE_CASES), encoding="utf-8")

            stdout_path = tmp_path / "out.log"
            stderr_path = tmp_path / "err.log"
            partial_jsonl = tmp_path / "partial.jsonl"

            # Child script writes warmup + 1 partial measured row, flushes, then sleeps past timeout
            script = (
                "import json, pathlib, sys, time\n"
                f"p = pathlib.Path({str(partial_jsonl)!r})\n"
                "with p.open('x', encoding='utf-8') as f:\n"
                "    f.write(json.dumps({'type':'outcome','case_id':'c1','repetition':-1,'warmup':True,'pass':True,'wall_s':0.1}) + '\\n')\n"
                "    f.write(json.dumps({'type':'outcome','case_id':'c1','repetition':0,'warmup':False,'pass':True,'wall_s':0.2,'first_visible_answer_s':0.05}) + '\\n')\n"
                "    f.flush()\n"
                "    print('started child', flush=True)\n"
                "    time.sleep(10)\n"
            )
            fake_sample = {
                "timestamp": "2026-11-15T12:00:00+00:00",
                "nvidia_smi": {"status": "ok", "ready": True, "vram_used_mib": 6144.0,
                               "vram_total_mib": 16384.0, "gpu_util_pct": 85.0},
                "meminfo": {"status": "ok", "mem_used_mib": 4096.0,
                            "mem_available_mib": 12000.0, "mem_total_mib": 16096.0},
                "ollama_ps": {"status": "ok", "placement": "full_gpu",
                              "size_bytes": 5000, "size_vram_bytes": 5000, "models": ["m1"]},
            }
            with patch.object(bs, "sample_once", return_value=fake_sample):
                rc, timed_out, samples = bs.run_model_subprocess(
                    [sys.executable, "-c", script],
                    stdout_path, stderr_path, model_timeout=0.3,
                    base_url="http://127.0.0.1:11434", sample_interval=0.1)

            self.assertTrue(timed_out)
            self.assertIn("started child", stdout_path.read_text(encoding="utf-8"))
            tel_summary = bs.summarize_telemetry(samples, 0.1)
            self.assertEqual(tel_summary["observed_gpu_placement"], "full_gpu")
            self.assertEqual(tel_summary["sampled_peak_vram_mib"], 6144.0)

            summary = bs.summarize_model_run(
                SAMPLE_CASES, repetitions=1, jsonl_path=partial_jsonl,
                returncode=rc, timed_out=timed_out, telemetry_summary=tel_summary)
            self.assertTrue(summary["timed_out"])
            self.assertFalse(summary["benchmark_success"])
            self.assertEqual(summary["schedule"]["expected_measured_trials"], 3)
            self.assertEqual(summary["schedule"]["recorded_measured_trials"], 1)
            self.assertEqual(summary["schedule"]["missing_or_incomplete_measured_trials"], 2)
            self.assertEqual(summary["strict_format_grade"]["passed"], 1)
            self.assertEqual(summary["strict_format_grade"]["failed_or_missing"], 2)

            # Verify session directory protection against overwriting
            session_dir = bs.create_session_dir(tmp_path / "sessions")
            (session_dir / "session.json").write_text("{}", encoding="utf-8")
            with self.assertRaises(FileExistsError):
                bs.create_session_dir(session_dir)


if __name__ == "__main__":
    unittest.main()
