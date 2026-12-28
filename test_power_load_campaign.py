import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent / "power"))
import gpu_load  # noqa: E402
import load_campaign  # noqa: E402
import load_report  # noqa: E402
import power_logger as pl  # noqa: E402

MIB = 1024 * 1024


class VramAllocationPlanning(unittest.TestCase):
    def test_clamps_to_free_minus_headroom_and_aligns_mib(self):
        total = 16000 * MIB
        free = 15800 * MIB
        # 10%..95% fit under free - 192 MiB = 15608 MiB
        self.assertEqual(gpu_load.plan_vram_alloc_bytes(total, free, 0.10, 192), 1600 * MIB)
        self.assertEqual(gpu_load.plan_vram_alloc_bytes(total, free, 0.25, 192), 4000 * MIB)
        self.assertEqual(gpu_load.plan_vram_alloc_bytes(total, free, 0.50, 192), 8000 * MIB)
        self.assertEqual(gpu_load.plan_vram_alloc_bytes(total, free, 0.75, 192), 12000 * MIB)
        self.assertEqual(gpu_load.plan_vram_alloc_bytes(total, free, 0.90, 192), 14400 * MIB)
        self.assertEqual(gpu_load.plan_vram_alloc_bytes(total, free, 0.95, 192), 15200 * MIB)
        # 99% (15840 MiB) must be clamped to 15608 MiB
        self.assertEqual(gpu_load.plan_vram_alloc_bytes(total, free, 0.99, 192), 15608 * MIB)

    def test_rejects_invalid_fractions_and_handles_tiny_free_memory(self):
        for bad in (0.0, -0.1, 1.01):
            with self.assertRaises(ValueError):
                gpu_load.plan_vram_alloc_bytes(16000 * MIB, 15000 * MIB, bad, 192)
        self.assertEqual(gpu_load.plan_vram_alloc_bytes(16000 * MIB, 100 * MIB, 0.5, 192), 0)
        # Odd byte counts align down to whole MiB
        result = gpu_load.plan_vram_alloc_bytes(16380 * MIB + 555, 16380 * MIB, 0.5, 192)
        self.assertEqual(result % MIB, 0)
        self.assertEqual(result, 8190 * MIB)


class DutyCycleTiming(unittest.TestCase):
    def test_duty_sleep_seconds(self):
        self.assertAlmostEqual(gpu_load.duty_sleep_seconds(0.1, 0.10), 0.9)
        self.assertAlmostEqual(gpu_load.duty_sleep_seconds(0.1, 0.25), 0.3)
        self.assertAlmostEqual(gpu_load.duty_sleep_seconds(0.1, 0.50), 0.1)
        self.assertAlmostEqual(gpu_load.duty_sleep_seconds(0.3, 0.75), 0.1)
        self.assertEqual(gpu_load.duty_sleep_seconds(0.2, 1.0), 0.0)
        self.assertEqual(gpu_load.duty_sleep_seconds(0.0, 0.5), 0.0)
        for bad in (0.0, -0.5, 1.5):
            with self.assertRaises(ValueError):
                gpu_load.duty_sleep_seconds(0.1, bad)


class ThermalWatchdogTest(unittest.TestCase):
    def test_transient_spike_resets_and_sustained_heat_trips(self):
        wd = gpu_load.ThermalWatchdog(gpu_limit_c=83.0, cpu_limit_c=90.0, hold_s=15.0)
        self.assertIsNone(wd.update(0.0, 84.0, 60.0))
        self.assertIsNone(wd.update(10.0, 85.0, 60.0))
        # Drops back below limit before 15 s -> resets
        self.assertIsNone(wd.update(12.0, 82.0, 60.0))
        self.assertIsNone(wd.update(20.0, 84.0, 60.0))
        self.assertIsNone(wd.update(34.0, 84.0, 60.0))
        reason = wd.update(35.0, 84.0, 60.0)
        self.assertIsNotNone(reason)
        self.assertIn("gpu_temp", reason)

    def test_cpu_sustained_over_limit_trips_and_none_resets(self):
        wd = gpu_load.ThermalWatchdog(gpu_limit_c=83.0, cpu_limit_c=90.0, hold_s=15.0)
        self.assertIsNone(wd.update(0.0, 50.0, 91.0))
        self.assertIsNone(wd.update(10.0, 50.0, None))
        self.assertIsNone(wd.update(20.0, 50.0, 91.0))
        reason = wd.update(35.0, 50.0, 92.0)
        self.assertIsNotNone(reason)
        self.assertIn("cpu_temp", reason)


class ScheduleIntegrity(unittest.TestCase):
    def test_full_and_smoke_schedules(self):
        full = load_campaign.build_schedule("full")
        full_names = [p["name"] for p in full]
        self.assertEqual(len(full_names), len(set(full_names)))
        self.assertTrue(all(p["duration_s"] > 0 for p in full))
        full_hours = sum(p["duration_s"] for p in full) / 3600.0
        self.assertGreaterEqual(full_hours, 4.5)
        self.assertLessEqual(full_hours, 5.5)
        blocks = {p["block"] for p in full}
        self.assertEqual(blocks, {"A", "B", "C", "D", "E", "F", "G"})
        b_fracs = [p["fraction"] for p in full if p["block"] == "B"]
        c_fracs = [p["fraction"] for p in full if p["block"] == "C" and p["kind"] == "vram_active"]
        expected_fracs = [0.10, 0.25, 0.50, 0.75, 0.90, 0.95, 0.99]
        self.assertEqual(b_fracs, expected_fracs)
        self.assertEqual(c_fracs, expected_fracs)

        smoke = load_campaign.build_schedule("smoke")
        smoke_names = [p["name"] for p in smoke]
        self.assertEqual(len(smoke_names), len(set(smoke_names)))
        self.assertTrue(all(p["duration_s"] > 0 for p in smoke))
        smoke_s = sum(p["duration_s"] for p in smoke)
        self.assertLess(smoke_s, 240)
        self.assertGreater(smoke_s, 60)

        with self.assertRaises(ValueError):
            load_campaign.build_schedule("unknown")


def add_sample(db, ts, **values):
    cols = ["ts"] + list(values)
    db.execute(f"INSERT INTO sample ({','.join(cols)}) VALUES ({','.join('?' * len(cols))})",
               [ts] + list(values.values()))


class LoadReportTest(unittest.TestCase):
    def test_report_discards_settle_window_and_fits_linear_vs_nonlinear(self):
        db = pl.connect(":memory:")
        self.addCleanup(db.close)

        phases = []
        t0 = 1_700_000_000
        # Linear GPU duty sweep: wall_w = 50 + 1.5 * duty_pct
        for idx, duty in enumerate((0.10, 0.25, 0.50, 0.75, 1.00)):
            start = t0 + idx * 300
            end = start + 240
            # Spike inside settle window must be ignored
            add_sample(db, start + 10, cpu_pct=1.0, cpu_w=20.0, gpu_pct=99, gpu_w=160.0,
                       gpu_mem_mb=200, gpu_temp=40, cpu_temp=35)
            db.execute("INSERT INTO wall VALUES (?, 'plug', ?)", (start + 10, 300.0))
            wall_val = 50.0 + 150.0 * duty
            for s in range(start + 70, end, 10):
                add_sample(db, s, cpu_pct=2.0, cpu_w=20.0, gpu_pct=int(duty * 100),
                           gpu_w=10.0 + 150.0 * duty, gpu_mem_mb=200, gpu_temp=50, cpu_temp=40)
            for s in range(start + 70, end, 30):
                db.execute("INSERT INTO wall VALUES (?, 'plug', ?)", (s, wall_val))
            phases.append({
                "name": f"D{idx + 1}_gpu_duty_{int(duty * 100)}",
                "block": "D",
                "kind": "gpu_duty",
                "duty": duty,
                "start_ts": start,
                "end_ts": end,
                "status": "ok",
            })

        # Non-linear idle VRAM sweep: flat until 90%, jumps at 95% and 99%
        vram_wall = {0.10: 50.0, 0.50: 50.0, 0.90: 51.0, 0.95: 75.0, 0.99: 110.0}
        for idx, (frac, w) in enumerate(vram_wall.items()):
            start = t0 + 2000 + idx * 300
            end = start + 240
            for s in range(start + 70, end, 10):
                add_sample(db, s, cpu_pct=1.0, cpu_w=20.0, gpu_pct=0, gpu_w=10.0,
                           gpu_mem_mb=int(frac * 16000), gpu_temp=35, cpu_temp=35)
            for s in range(start + 70, end, 30):
                db.execute("INSERT INTO wall VALUES (?, 'plug', ?)", (s, w))
            phases.append({
                "name": f"B{idx + 1}_vram_idle_{int(frac * 100)}",
                "block": "B",
                "kind": "vram_idle",
                "fraction": frac,
                "achieved_vram_pct": frac * 100.0,
                "start_ts": start,
                "end_ts": end,
                "status": "ok",
            })

        report = load_report.build_report(phases, db, price=0.479, alt_price=0.35, settle_s=60)
        d1 = next(p for p in report["phases"] if p["name"] == "D1_gpu_duty_10")
        self.assertAlmostEqual(d1["avg_wall_w"], 65.0, places=2)
        self.assertAlmostEqual(d1["avg_cpu_gpu_w"], 45.0, places=2)
        self.assertAlmostEqual(d1["avg_rest_w"], 20.0, places=2)
        self.assertAlmostEqual(d1["eur_month_primary"], pl.eur_per_month(65.0, 0.479), places=2)
        self.assertAlmostEqual(d1["eur_month_alt"], pl.eur_per_month(65.0, 0.35), places=2)

        duty_fit = report["linearity"]["gpu_duty"]["wall_w"]
        self.assertAlmostEqual(duty_fit["r2"], 1.0, places=4)
        self.assertAlmostEqual(duty_fit["slope"], 1.5, places=4)
        self.assertAlmostEqual(duty_fit["intercept"], 50.0, places=4)

        vram_fit = report["linearity"]["vram_idle"]["wall_w"]
        self.assertLess(vram_fit["r2"], 0.85)
        self.assertGreater(vram_fit["max_abs_residual"], 10.0)

        md = load_report.render_markdown(report)
        self.assertIn("D1_gpu_duty_10", md)
        self.assertIn("gpu_duty", md)
        self.assertIn("R²", md)
        json.dumps(report, allow_nan=False)

    def test_missing_sensor_does_not_zero_component_watts(self):
        db = pl.connect(":memory:")
        self.addCleanup(db.close)
        start, end = 1000, 1200
        add_sample(db, 1070, cpu_pct=1.0, cpu_w=None, gpu_pct=0, gpu_w=12.0)
        db.execute("INSERT INTO wall VALUES (?, 'plug', ?)", (1070, 55.0))
        report = load_report.build_report(
            [{"name": "A1", "block": "A", "kind": "idle_no_ollama",
              "start_ts": start, "end_ts": end, "status": "ok"}],
            db, settle_s=60)
        p = report["phases"][0]
        self.assertEqual(p["avg_wall_w"], 55.0)
        self.assertIsNone(p["avg_cpu_w"])
        self.assertIsNone(p["avg_cpu_gpu_w"])
        self.assertIsNone(p["avg_rest_w"])


if __name__ == "__main__":
    unittest.main()
