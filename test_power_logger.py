import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent / "power"))
import anker_plug  # noqa: E402
import power_logger as pl  # noqa: E402


class Counters(unittest.TestCase):
    def test_rate(self):
        self.assertEqual(pl.rate(300, 100, 10), 20)
        self.assertIsNone(pl.rate(5, None, 10))

    def test_reset_is_unknown_but_wrap_is_counted(self):
        self.assertIsNone(pl.rate(5, 100, 10))
        self.assertEqual(pl.rate(5, 95, 10, wrap=100), 1)

    def test_cpu_excludes_idle_iowait_and_guest(self):
        self.assertEqual(pl.parse_cpu("cpu  10 0 10 70 10 0 0 0 9 9\n"), (20, 100))

    def test_net_ignores_tunnel_and_loopback(self):
        line = "{}: 100 0 0 0 0 0 0 0 7 0 0 0 0 0 0 0"
        text = "h\nh\n" + "\n".join(line.format(n) for n in ("lo", "wlx1", "tailscale0"))
        self.assertEqual(pl.parse_net(text), (100, 7))

    def test_disk_ignores_partitions(self):
        text = "259 0 nvme0n1 1 0 2 0 1 0 4 0\n259 1 nvme0n1p1 1 0 2 0 1 0 4 0\n"
        self.assertEqual(pl.parse_disk(text, lambda n: n == "nvme0n1"), (1024, 2048))


class Processes(unittest.TestCase):
    def test_unit(self):
        self.assertEqual(pl.unit_of("0::/system.slice/ssh.service\n"), "ssh.service")
        self.assertEqual(pl.unit_of("0::/\n"), "")

    def test_new_and_reused_pids(self):
        old = {("a", "u", ""): [1, {("1", "50"): 900}, 0]}
        new = {("a", "u", ""): [2, {("1", "99"): 100, ("2", "60"): 100}, 1048576]}
        self.assertEqual(pl.rank_processes(new, old, 10, 100), [("a", "u", "", 2, 20.0, 1.0)])


class Plug(unittest.TestCase):
    PLUGS = {"1": {"device_pn": "A17X8", "alias": "SP AI PC"},
             "2": {"device_pn": "A17X8", "alias": "Fridge"},
             "3": {"device_pn": "A17C1", "alias": "AI PC battery"}}

    def test_only_the_named_plug_is_read(self):
        self.assertEqual(anker_plug.choose_plug(self.PLUGS, "ai pc"), "1")
        for name in ("", "tv"):
            with self.assertRaises(SystemExit):
                anker_plug.choose_plug(self.PLUGS, name)

    def test_reading(self):
        self.assertEqual(anker_plug.reading({"power": 49.04, "voltage": 225.3})["watts"], 49.0)
        self.assertEqual(anker_plug.reading({"power": 0})["watts"], 0)
        self.assertIsNone(anker_plug.reading({"voltage": 225.3}))

    def test_handover_file(self):
        self.assertEqual(pl.plug_reading('{"ts": 5, "watts": 49.1}'), (5, 49.1))
        for bad in (None, "", "{}"):
            self.assertIsNone(pl.plug_reading(bad))


class Report(unittest.TestCase):
    def test_cost(self):
        self.assertAlmostEqual(pl.eur_per_month(60, 0.35), 15.34, places=2)

    def test_wall_joins_nearest_sample_only(self):
        db = pl.connect(":memory:")
        db.execute("INSERT INTO sample (ts, cpu_w, gpu_w, gpu_pct, cpu_pct, model) VALUES (1000,20,10,0,1,'m')")
        db.execute("INSERT INTO sample (ts, cpu_w, gpu_w, gpu_pct, cpu_pct, model) VALUES (1010,30,150,95,9,'m')")
        db.executemany("INSERT INTO wall VALUES (?, 'manual', ?)", [(1002, 50), (1011, 250), (5000, 999)])
        self.assertEqual(pl.summarize(db, 0), {"idle, model loaded": (1, 30, 1, 50),
                                               "GPU working": (1, 180, 1, 250)})

    def test_missing_sensor_is_not_zero_watts(self):
        db = pl.connect(":memory:")
        rows = [(1, 20, 100, 90, 1), (2, None, 100, 90, 1), (3, None, None, None, 1)]
        db.executemany("INSERT INTO sample (ts, cpu_w, gpu_w, gpu_pct, cpu_pct) VALUES (?,?,?,?,?)", rows)
        self.assertEqual(pl.summarize(db, 0), {"GPU working": (2, 120, 0, None),
                                               "unknown load": (1, None, 0, None)})


if __name__ == "__main__":
    unittest.main()
