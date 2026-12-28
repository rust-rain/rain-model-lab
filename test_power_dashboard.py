import http.client
import json
import sqlite3
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from urllib.parse import quote

sys.path.insert(0, str(Path(__file__).parent / "power"))
import dashboard as dash  # noqa: E402
import power_logger as pl  # noqa: E402


def add_sample(db, ts, **values):
    cols = ["ts"] + list(values)
    db.execute(f"INSERT INTO sample ({','.join(cols)}) VALUES ({','.join('?' * len(cols))})",
               [ts] + list(values.values()))


def add_wall(db, ts, watts, source="plug"):
    db.execute("INSERT INTO wall VALUES (?, ?, ?)", (ts, source, watts))


def memory_db(test):
    db = pl.connect(":memory:")
    test.addCleanup(db.close)
    return db


class Buckets(unittest.TestCase):
    def test_gap_is_null_not_zero_and_values_are_averaged(self):
        db = memory_db(self)
        now, hours = 100000, 1
        start = now - hours * 3600
        add_sample(db, start + 30, cpu_w=20, gpu_w=10, cpu_pct=5, gpu_pct=0,
                   ram_used_mb=1000, gpu_mem_mb=1000, disk_read_kbs=40, disk_write_kbs=10,
                   net_rx_kbs=10, net_tx_kbs=5)
        add_sample(db, start + 40, cpu_w=40, gpu_w=20, cpu_pct=15, gpu_pct=10,
                   ram_used_mb=1500, gpu_mem_mb=2000, disk_read_kbs=20, disk_write_kbs=30,
                   net_rx_kbs=20, net_tx_kbs=5)
        add_sample(db, start + 3600 - 20, cpu_w=30, gpu_w=5, cpu_pct=1, gpu_pct=50,
                   ram_used_mb=1200, gpu_mem_mb=None, disk_read_kbs=None, disk_write_kbs=10,
                   net_rx_kbs=4, net_tx_kbs=None)
        add_wall(db, start + 30, 50)
        add_wall(db, start + 45, 70)

        data = dash.build_data(db, now, hours, 0.35)
        buckets = data["buckets"]
        self.assertEqual(len(buckets), 60)
        self.assertEqual(data["bucket_seconds"], 60)

        first = buckets[0]
        self.assertEqual(first["wall_w"], 60)
        self.assertEqual(first["cpu_w"], 30)
        self.assertEqual(first["gpu_w"], 15)
        self.assertEqual(first["cpu_pct"], 10)
        self.assertEqual(first["gpu_pct"], 5)
        self.assertEqual(first["ram_used_mb"], 1250)
        self.assertEqual(first["gpu_mem_mb"], 1500)
        self.assertEqual(first["disk_kbs"], 50)
        self.assertEqual(first["net_kbs"], 20)

        gap = buckets[30]
        self.assertIsNone(gap["wall_w"])
        self.assertIsNone(gap["cpu_w"])
        self.assertIsNone(gap["gpu_w"])
        self.assertIsNone(gap["cpu_pct"])
        self.assertIsNone(gap["gpu_pct"])
        self.assertIsNone(gap["ram_used_mb"])
        self.assertIsNone(gap["gpu_mem_mb"])
        self.assertIsNone(gap["disk_kbs"])
        self.assertIsNone(gap["net_kbs"])
        self.assertNotEqual(gap["wall_w"], 0)

        last = buckets[-1]
        self.assertIsNone(last["wall_w"])
        self.assertIsNone(last["gpu_mem_mb"])
        self.assertEqual(last["disk_kbs"], 10)
        self.assertEqual(last["net_kbs"], 4)

    def test_bucket_counts_and_spacing_for_all_periods(self):
        db = memory_db(self)
        self.assertIn(72, dash.VALID_HOURS)
        self.assertEqual(dash.bucket_step(72), 900)
        for hours in dash.VALID_HOURS:
            data = dash.build_data(db, 100000, hours, 0.35)
            buckets = data["buckets"]
            self.assertGreater(len(buckets), 0)
            self.assertLessEqual(len(buckets), 300)
            step = data["bucket_seconds"]
            self.assertEqual(step, dash.bucket_step(hours))
            self.assertEqual(buckets[0]["t"], 100000 - hours * 3600)
            for before, after in zip(buckets, buckets[1:]):
                self.assertEqual(after["t"] - before["t"], step)
        self.assertEqual(len(dash.build_data(db, 100000, 72, 0.35)["buckets"]), 288)


class Energy(unittest.TestCase):
    def test_kwh_skips_gaps_and_manual_readings_and_summary(self):
        db = memory_db(self)
        now, hours = 100000, 1
        add_sample(db, 96500, cpu_w=20, gpu_w=10, cpu_pct=1, gpu_pct=0, model="m")
        # 120 s interval counts; 130 s interval is a gap; 30 s interval counts.
        add_wall(db, 96500, 100)
        add_wall(db, 96620, 100)
        add_wall(db, 96750, 500)
        add_wall(db, 96780, 500)
        # manual readings must be ignored everywhere
        add_wall(db, 96550, 9999, source="manual")
        add_wall(db, 99990, 5000, source="manual")

        data = dash.build_data(db, now, hours, 1.0)
        summary = data["summary"]
        expected_kwh = (100 * 120 + 500 * 30) / 3_600_000
        self.assertAlmostEqual(summary["kwh"], expected_kwh, places=6)
        self.assertAlmostEqual(summary["cost_eur"], expected_kwh, places=4)
        self.assertEqual(summary["avg_wall_w"], 300)
        self.assertEqual(summary["min_wall_w"], 100)
        self.assertEqual(summary["max_wall_w"], 500)
        self.assertAlmostEqual(summary["hours_logged"], 10 / 3600, places=4)
        self.assertAlmostEqual(summary["eur_per_month"], pl.eur_per_month(300, 1.0), places=2)

        # newest reading is the plug reading, not the newer manual reading
        self.assertEqual(data["latest"]["wall_w"], 500)
        self.assertEqual(data["latest"]["wall_ts"], 96780)
        self.assertEqual(data["latest"]["wall_age_s"], now - 96780)
        # bucket where the manual reading sits stays empty
        manual_bucket = data["buckets"][(99990 - (now - 3600)) // 60]
        self.assertIsNone(manual_bucket["wall_w"])

    def test_only_gaps_gives_zero_measured_energy(self):
        db = memory_db(self)
        add_wall(db, 96000, 100)
        add_wall(db, 96500, 100)  # 500 s > 120 s
        data = dash.build_data(db, 100000, 1, 0.35)
        self.assertEqual(data["summary"]["kwh"], 0.0)
        self.assertEqual(data["summary"]["cost_eur"], 0.0)

    def test_empty_database(self):
        db = memory_db(self)
        data = dash.build_data(db, 100000, 24, 0.35)
        self.assertEqual(data["now"], 100000)
        self.assertEqual(data["hours"], 24)
        self.assertEqual(data["price"], 0.35)
        self.assertIsNone(data["latest"]["sample"])
        self.assertIsNone(data["latest"]["wall_w"])
        self.assertIsNone(data["latest"]["wall_ts"])
        self.assertIsNone(data["latest"]["wall_age_s"])
        summary = data["summary"]
        for key in ("avg_wall_w", "min_wall_w", "max_wall_w", "kwh", "cost_eur", "eur_per_month"):
            self.assertIsNone(summary[key], key)
        self.assertEqual(summary["hours_logged"], 0.0)
        self.assertEqual(data["states"], {})
        self.assertEqual(data["processes"], [])
        self.assertEqual(len(data["buckets"]), 288)
        for bucket in data["buckets"]:
            for key in ("wall_w", "cpu_w", "gpu_w", "cpu_pct", "gpu_pct",
                        "ram_used_mb", "gpu_mem_mb", "disk_kbs", "net_kbs"):
                self.assertIsNone(bucket[key], key)
        json.dumps(data, allow_nan=False)


class MissingValues(unittest.TestCase):
    def test_null_sensors_stay_null_in_buckets_states_and_latest(self):
        db = memory_db(self)
        now = 100000
        start = now - 3600
        add_sample(db, start + 10)  # every value NULL
        data = dash.build_data(db, now, 1, 0.35)
        bucket = data["buckets"][0]
        self.assertIsNone(bucket["cpu_w"])
        self.assertIsNone(bucket["gpu_w"])
        self.assertIsNone(bucket["cpu_pct"])
        self.assertIsNone(bucket["gpu_pct"])
        self.assertIsNone(bucket["ram_used_mb"])
        self.assertIsNone(bucket["gpu_mem_mb"])
        self.assertIsNone(bucket["disk_kbs"])
        self.assertIsNone(bucket["net_kbs"])
        self.assertIsNone(bucket["wall_w"])
        self.assertIsNone(data["latest"]["sample"]["cpu_w"])
        self.assertIsNone(data["latest"]["sample"]["model"])
        self.assertIn("unknown load", data["states"])
        self.assertAlmostEqual(data["states"]["unknown load"]["hours"], 10 / 3600, places=4)
        self.assertIsNone(data["states"]["unknown load"]["avg_wall_w"])
        self.assertIsNone(data["states"]["unknown load"]["avg_cpu_gpu_w"])
        self.assertIsNone(data["states"]["unknown load"]["avg_rest_w"])
        self.assertIsNone(data["states"]["unknown load"]["eur_per_month"])

    def test_null_sensors_do_not_zero_average_or_net_sum(self):
        db = memory_db(self)
        now = 100000
        start = now - 3600
        add_sample(db, start + 10, cpu_w=None, gpu_w=8, cpu_pct=None, gpu_pct=None,
                   ram_used_mb=None, gpu_mem_mb=None, disk_read_kbs=None, disk_write_kbs=10,
                   net_rx_kbs=None, net_tx_kbs=5)
        add_sample(db, start + 20, cpu_w=20, gpu_w=None, cpu_pct=5, gpu_pct=None,
                   ram_used_mb=500, gpu_mem_mb=4096, disk_read_kbs=5, disk_write_kbs=None,
                   net_rx_kbs=10, net_tx_kbs=None)
        data = dash.build_data(db, now, 1, 0.35)
        bucket = data["buckets"][0]
        self.assertEqual(bucket["cpu_w"], 20)
        self.assertEqual(bucket["gpu_w"], 8)
        self.assertEqual(bucket["cpu_pct"], 5)
        self.assertIsNone(bucket["gpu_pct"])
        self.assertEqual(bucket["ram_used_mb"], 500)
        self.assertEqual(bucket["gpu_mem_mb"], 4096)
        self.assertEqual(bucket["disk_kbs"], 7.5)
        self.assertEqual(bucket["net_kbs"], 7.5)


class StatesAndProcesses(unittest.TestCase):
    def test_states_use_state_of_and_plug_watts_only(self):
        db = memory_db(self)
        now = 100000
        start = now - 3600
        add_sample(db, 96410, gpu_pct=50, cpu_pct=10, model="m")   # GPU working
        add_sample(db, 96420, gpu_pct=0, cpu_pct=20, model="m")    # CPU working
        add_sample(db, 96430, gpu_pct=0, cpu_pct=0, model="m")     # idle, model loaded
        add_sample(db, 96440, gpu_pct=0, cpu_pct=0, model=None)    # idle, no model
        add_sample(db, 96450, gpu_pct=None, cpu_pct=5, model=None)  # unknown load
        add_wall(db, 96412, 200)
        add_wall(db, 96432, 60)
        add_wall(db, 96421, 999, source="manual")
        add_wall(db, 99000, 50, source="manual")

        data = dash.build_data(db, now, 1, 0.5)
        states = data["states"]
        self.assertEqual(set(states), {
            "GPU working", "CPU working", "idle, model loaded", "idle, no model", "unknown load"
        })
        for state in states:
            self.assertAlmostEqual(states[state]["hours"], 10 / 3600, places=4)
        self.assertEqual(states["GPU working"]["avg_wall_w"], 200)
        self.assertAlmostEqual(states["GPU working"]["eur_per_month"],
                               pl.eur_per_month(200, 0.5), places=2)
        self.assertEqual(states["idle, model loaded"]["avg_wall_w"], 60)
        self.assertIsNone(states["CPU working"]["avg_wall_w"])
        self.assertIsNone(states["CPU working"]["eur_per_month"])
        self.assertIsNone(states["idle, no model"]["avg_wall_w"])

    def test_state_component_and_rest_watts_skip_partial_sensors(self):
        db = memory_db(self)
        now = 100000
        # GPU working: one complete sample (40 + 120 = 160 W), one missing cpu_w (excluded)
        add_sample(db, 96410, gpu_pct=50, cpu_pct=10, cpu_w=40, gpu_w=120, model="m")
        add_sample(db, 96420, gpu_pct=60, cpu_pct=10, cpu_w=None, gpu_w=150, model="m")
        add_wall(db, 96412, 200)
        # CPU working: missing gpu_w so component and rest stay None
        add_sample(db, 96510, gpu_pct=0, cpu_pct=40, cpu_w=50, gpu_w=None, model="m")
        add_wall(db, 96512, 100)
        # idle, model loaded: complete component watts, no plug reading so rest stays None
        add_sample(db, 96610, gpu_pct=0, cpu_pct=1, cpu_w=20, gpu_w=10, model="m")

        states = dash.build_data(db, now, 1, 0.5)["states"]
        self.assertEqual(states["GPU working"]["avg_cpu_gpu_w"], 160.0)
        self.assertEqual(states["GPU working"]["avg_rest_w"], 40.0)
        self.assertIsNone(states["CPU working"]["avg_cpu_gpu_w"])
        self.assertIsNone(states["CPU working"]["avg_rest_w"])
        self.assertEqual(states["idle, model loaded"]["avg_cpu_gpu_w"], 30.0)
        self.assertIsNone(states["idle, model loaded"]["avg_rest_w"])

    def test_short_burst_does_not_look_like_constant_load(self):
        db = memory_db(self)
        now = 100000
        for minute in range(10):
            db.execute("INSERT INTO process VALUES (?,?,?,?,?,?,?)",
                       (now - 60 * minute, "steady", "u", "", 1, 20, 10))
        db.execute("INSERT INTO process VALUES (?,?,?,?,?,?,?)",
                   (now, "burst", "u", "", 1, 100, 10))
        db.execute("INSERT INTO process VALUES (?,?,?,?,?,?,?)",
                   (now, "kworker/1:2-events", "root", "", 1, 500, 0))
        procs = dash.build_data(db, now, 1, 0.35)["processes"]
        self.assertEqual([(p["name"], p["avg_cpu_pct"]) for p in procs],
                         [("steady", 20), ("burst", 10)])

    def test_top_eight_processes_by_average_cpu(self):
        db = memory_db(self)
        now = 100000
        start = now - 3600
        for i in range(1, 11):
            unit = f"svc{i}.service" if i % 2 == 0 else ""
            db.execute("INSERT INTO process VALUES (?,?,?,?,?,?,?)",
                       (start + 10, f"p{i}", "u", unit, 1, i * 1.0, 100 + i))
            db.execute("INSERT INTO process VALUES (?,?,?,?,?,?,?)",
                       (start + 70, f"p{i}", "u", unit, 1, i * 3.0, 50 + i))
        # outside the window and a NULL-CPU row must not reach the top 8
        db.execute("INSERT INTO process VALUES (?,?,?,?,?,?,?)",
                   (start - 100, "old", "u", "old.service", 1, 999.0, 999.0))
        db.execute("INSERT INTO process VALUES (?,?,?,?,?,?,?)",
                   (start + 10, "nocpu", "u", "x.service", 1, None, 50.0))

        data = dash.build_data(db, now, 1, 0.35)
        procs = data["processes"]
        self.assertEqual(len(procs), 8)
        self.assertEqual([p["name"] for p in procs],
                         [f"p{i}" for i in range(10, 2, -1)])
        self.assertEqual(procs[0]["unit"], "svc10.service")
        self.assertEqual(procs[0]["avg_cpu_pct"], 20.0)
        self.assertEqual(procs[0]["max_rss_mb"], 110.0)
        self.assertEqual(procs[-1]["name"], "p3")
        self.assertEqual(procs[-1]["unit"], "")
        self.assertEqual(procs[-1]["avg_cpu_pct"], 6.0)
        self.assertEqual(procs[-1]["max_rss_mb"], 103.0)

    def test_latest_uses_newest_sample_and_plug(self):
        db = memory_db(self)
        add_sample(db, 99800, cpu_pct=1, model="old")
        add_sample(db, 99900, cpu_pct=12, cpu_w=25, gpu_w=5, ram_used_mb=1234,
                   gpu_pct=4, gpu_temp=41, model="gemma")
        add_wall(db, 99850, 40)
        add_wall(db, 99910, 55)
        add_wall(db, 99990, 5000, source="manual")
        data = dash.build_data(db, 100000, 1, 0.35)
        latest = data["latest"]
        self.assertEqual(latest["sample"]["ts"], 99900)
        self.assertEqual(latest["sample"]["model"], "gemma")
        self.assertEqual(latest["sample_age_s"], 100)
        self.assertEqual(latest["wall_w"], 55)
        self.assertEqual(latest["wall_ts"], 99910)
        self.assertEqual(latest["wall_age_s"], 90)


class ValidationAndHttp(unittest.TestCase):
    def test_parse_hours_accepts_only_allowed_values(self):
        for hours in dash.VALID_HOURS:
            self.assertEqual(dash.parse_hours(f"hours={hours}"), hours)
        for bad in ("", "hours=", "hours=0", "hours=2", "hours=25", "hours=abc",
                    "hours=-1", "hours=1.0", "hours=1&hours=1", "hours=" + quote(" 1")):
            with self.assertRaises(ValueError, msg=bad):
                dash.parse_hours(bad)
        db = memory_db(self)
        with self.assertRaises(ValueError):
            dash.build_data(db, 100000, 2, 0.35)

    def test_open_readonly_does_not_write(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "power.db"
            db = pl.connect(path)
            add_sample(db, 1000, cpu_w=10)
            add_wall(db, 1000, 50)
            db.commit()
            db.close()
            ro = dash.open_readonly(path)
            try:
                self.assertEqual(ro.execute("SELECT COUNT(*) FROM sample").fetchone()[0], 1)
                with self.assertRaises(sqlite3.OperationalError):
                    ro.execute("INSERT INTO wall VALUES (2000, 'plug', 1)")
            finally:
                ro.close()

    def test_http_endpoints(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "power.db"
            db = pl.connect(path)
            now = int(time.time())
            for i in range(0, 3600, 10):
                add_sample(db, now - 3600 + i, cpu_w=10, gpu_w=5, cpu_pct=5, gpu_pct=1,
                           ram_used_mb=1000, model="m")
            for i in range(0, 3600, 30):
                add_wall(db, now - 3600 + i, 50)
            db.commit()
            db.close()

            server = dash.make_server(path, port=0, price=0.35)
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            port = server.server_address[1]
            try:
                def request(method, target):
                    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
                    try:
                        conn.request(method, target)
                        resp = conn.getresponse()
                        body = resp.read()
                        return resp.status, resp.getheader("Content-Type"), body
                    finally:
                        conn.close()

                status, ctype, body = request("GET", "/")
                self.assertEqual(status, 200)
                self.assertIn("text/html", ctype)
                html = body.decode("utf-8")
                self.assertIn("Stromverbrauch", html)
                self.assertIn("Keine aktuellen Werte", html)
                for needle in ('data-hours="72"', "chart-mem", "chart-io", "val-disk", "val-vram", "Rest"):
                    self.assertIn(needle, html)

                for hours in dash.VALID_HOURS:
                    status, ctype, body = request("GET", f"/api/data?hours={hours}")
                    self.assertEqual(status, 200)
                    self.assertIn("application/json", ctype)
                    data = json.loads(body)
                    self.assertEqual(data["hours"], hours)
                    self.assertGreater(len(data["buckets"]), 0)
                    self.assertLessEqual(len(data["buckets"]), 300)
                    self.assertEqual(data["price"], 0.35)

                for target in ("/api/data", "/api/data?hours=2", "/api/data?hours=abc",
                               "/api/data?hours=1&hours=1", "/api/data?hours="):
                    status, _, _ = request("GET", target)
                    self.assertEqual(status, 400, target)

                for target in ("/nope", "/power_logger.py", "/dashboard.py", "/api/data/",
                               "/power/dashboard.py"):
                    status, _, _ = request("GET", target)
                    self.assertEqual(status, 404, target)

                status, _, _ = request("POST", "/")
                self.assertEqual(status, 404)
                status, _, _ = request("HEAD", "/")
                self.assertEqual(status, 404)
            finally:
                server.shutdown()
                server.server_close()
                thread.join(timeout=5)
            # a second start on the same DB still works and the file was not changed
            db = dash.open_readonly(path)
            try:
                self.assertEqual(db.execute("SELECT COUNT(*) FROM sample").fetchone()[0], 360)
            finally:
                db.close()


if __name__ == "__main__":
    unittest.main()
