#!/usr/bin/env python3
"""Log what the AI server does, so that wall power can be explained later.

  power_logger.py run                       sample until stopped (systemd service)
  power_logger.py wall 49 [--at ISO_TIME]   add one smart plug reading
  power_logger.py report [--hours 24] [--price 0.35]
"""
import argparse
import bisect
import ctypes
import json
import os
import pwd
import signal
import sqlite3
import time
import urllib.request
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

DB = os.environ.get("POWER_LOGGER_DB", "/var/lib/power-logger/power.db")
BERLIN = ZoneInfo("Europe/Berlin")
INTERVAL = 10          # seconds between system samples
PROCESS_EVERY = 6      # process list on every 6th sample (once a minute)
TOP = 8                # processes kept per ranking (CPU, memory)
HOURS_PER_MONTH = 730.5
RAPL = Path("/sys/class/powercap/intel-rapl:0")
PLUG = Path("/run/anker-plug/latest.json")   # written by anker_plug.py

COLUMNS = (
    "ts", "cpu_pct", "cpu_w", "cpu_temp", "load1", "ram_used_mb", "swap_used_mb",
    "disk_read_kbs", "disk_write_kbs", "net_rx_kbs", "net_tx_kbs",
    "gpu_w", "gpu_pct", "gpu_mem_mb", "gpu_temp", "gpu_pstate", "model",
)
SCHEMA = f"""
CREATE TABLE IF NOT EXISTS sample (ts INTEGER PRIMARY KEY, {", ".join(COLUMNS[1:])});
CREATE TABLE IF NOT EXISTS process (ts INTEGER, name TEXT, user TEXT, unit TEXT,
  count INTEGER, cpu_pct REAL, rss_mb REAL);
CREATE INDEX IF NOT EXISTS process_ts ON process (ts);
CREATE TABLE IF NOT EXISTS wall (ts INTEGER, source TEXT, watts REAL, PRIMARY KEY (ts, source));
CREATE TABLE IF NOT EXISTS event (ts INTEGER, what TEXT);
"""


def connect(path=DB):
    db = sqlite3.connect(path, timeout=30)
    db.execute("PRAGMA journal_mode=WAL")
    db.execute("PRAGMA synchronous=NORMAL")
    db.executescript(SCHEMA)
    return db


def read(path):
    try:
        return Path(path).read_text()
    except OSError:
        return None


def rate(new, old, seconds, wrap=None):
    """Difference per second; None when it cannot be known (first sample, reset)."""
    if new is None or old is None or seconds <= 0:
        return None
    diff = new - old
    if diff < 0:
        if not wrap:
            return None
        diff += wrap
    return diff / seconds


def scaled(value, factor, digits=1):
    return None if value is None else round(value * factor, digits)


# --- raw counters -----------------------------------------------------------

def parse_cpu(stat):
    """Return (busy, total) ticks. guest time is already part of user time."""
    ticks = [int(x) for x in stat.splitlines()[0].split()[1:9]]
    return sum(ticks) - ticks[3] - ticks[4], sum(ticks)


def parse_meminfo(text):
    kb = {line.split(":")[0]: int(line.split()[1]) for line in text.splitlines() if ":" in line}
    return ((kb["MemTotal"] - kb["MemAvailable"]) // 1024,
            (kb["SwapTotal"] - kb["SwapFree"]) // 1024)


def parse_net(text):
    """Bytes over physical interfaces. Tunnels would count the same traffic twice."""
    rx = tx = 0
    for line in text.splitlines()[2:]:
        name, _, rest = line.partition(":")
        if name.strip().startswith(("en", "eth", "wl")):
            fields = rest.split()
            rx, tx = rx + int(fields[0]), tx + int(fields[8])
    return rx, tx


def is_disk(name):
    return Path(f"/sys/block/{name}/device").exists()


def parse_disk(text, is_disk=is_disk):
    """Bytes read and written on physical disks (sectors are 512 bytes)."""
    read_b = write_b = 0
    for line in text.splitlines():
        fields = line.split()
        if is_disk(fields[2]):
            read_b, write_b = read_b + int(fields[5]) * 512, write_b + int(fields[9]) * 512
    return read_b, write_b


def cpu_temp():
    for path in Path("/sys/class/hwmon").glob("*/name"):
        if (read(path) or "").strip() == "k10temp":
            value = read(path.parent / "temp1_input")
            return round(int(value) / 1000, 1) if value else None
    return None


def counters():
    energy = read(RAPL / "energy_uj")
    return {
        "mono": time.monotonic(),
        "cpu": parse_cpu(read("/proc/stat")),
        "net": parse_net(read("/proc/net/dev")),
        "disk": parse_disk(read("/proc/diskstats")),
        "energy": int(energy) if energy else None,
    }


# --- GPU and model ----------------------------------------------------------

class Gpu:
    """Direct NVML calls. All values are None when no NVIDIA driver answers."""

    def __init__(self):
        self.lib = None
        try:
            lib = ctypes.CDLL("libnvidia-ml.so.1")
            self.handle = ctypes.c_void_p()
            if lib.nvmlInit_v2() == 0 and \
                    lib.nvmlDeviceGetHandleByIndex_v2(0, ctypes.byref(self.handle)) == 0:
                self.lib = lib
        except OSError:
            pass

    def _uint(self, name, *args):
        value = ctypes.c_uint()
        code = getattr(self.lib, name)(self.handle, *args, ctypes.byref(value))
        return value.value if code == 0 else None

    def read(self):
        if not self.lib:
            return {}
        util, mem = (ctypes.c_uint * 2)(), (ctypes.c_ulonglong * 3)()
        util_ok = self.lib.nvmlDeviceGetUtilizationRates(self.handle, util) == 0
        mem_ok = self.lib.nvmlDeviceGetMemoryInfo(self.handle, mem) == 0
        return {
            "gpu_w": scaled(self._uint("nvmlDeviceGetPowerUsage"), 1 / 1000),
            "gpu_pct": util[0] if util_ok else None,
            "gpu_mem_mb": mem[2] // 1048576 if mem_ok else None,
            "gpu_temp": self._uint("nvmlDeviceGetTemperature", ctypes.c_int(0)),
            "gpu_pstate": self._uint("nvmlDeviceGetPerformanceState"),
        }


def loaded_model():
    try:
        with urllib.request.urlopen("http://127.0.0.1:11434/api/ps", timeout=2) as reply:
            return ",".join(m["name"] for m in json.load(reply)["models"]) or None
    except (OSError, ValueError, KeyError):
        return None


def plug_reading(text):
    """(ts, watts) from the plug reader's file, or None."""
    try:
        data = json.loads(text)
        return int(data["ts"]), float(data["watts"])
    except (TypeError, ValueError, KeyError):
        return None


# --- processes --------------------------------------------------------------

def unit_of(cgroup):
    """Innermost systemd service or scope, e.g. 'ollama.service'."""
    parts = [p for p in (cgroup or "").strip().split("/") if p.endswith((".service", ".scope"))]
    return parts[-1] if parts else ""


def scan_processes():
    """{(name, user, unit): [count, cpu_ticks_by_pid, rss_bytes]}; never command lines."""
    page, found = os.sysconf("SC_PAGE_SIZE"), {}
    for entry in Path("/proc").iterdir():
        if not entry.name.isdigit():
            continue
        stat = read(entry / "stat")
        try:
            uid = entry.stat().st_uid
        except OSError:
            continue
        if not stat:
            continue
        name = stat[stat.index("(") + 1:stat.rindex(")")]
        fields = stat[stat.rindex(")") + 2:].split()
        try:
            user = pwd.getpwuid(uid).pw_name
        except KeyError:
            user = str(uid)
        row = found.setdefault((name, user, unit_of(read(entry / "cgroup"))), [0, {}, 0])
        row[0] += 1
        # PID plus start time, so that a reused PID is not mistaken for the old process
        row[1][(entry.name, fields[19])] = int(fields[11]) + int(fields[12])
        row[2] += int(fields[21]) * page
    return found


def rank_processes(new, old, seconds, hz, top=TOP):
    """Top groups by CPU (100 % = one core) and by memory."""
    rows = []
    for key, (count, ticks, rss) in new.items():
        before = old.get(key, [0, {}, 0])[1]
        # A process that started in between used all of its ticks in this window.
        used = sum(value - before.get(pid, 0) for pid, value in ticks.items())
        rows.append((*key, count, round(100 * used / hz / seconds, 1), round(rss / 1048576, 1)))
    by_cpu = sorted(rows, key=lambda r: -r[4])[:top]
    by_rss = sorted(rows, key=lambda r: -r[5])[:top]
    return [r for r in dict.fromkeys(by_cpu + by_rss) if r[4] > 0 or r[5] > 0]


# --- commands ---------------------------------------------------------------

def make_sample(new, old, gpu, model, wrap=None):
    seconds = new["mono"] - old["mono"]
    total = new["cpu"][1] - old["cpu"][1]
    ram, swap = parse_meminfo(read("/proc/meminfo"))
    kb = lambda key, i: scaled(rate(new[key][i], old[key][i], seconds), 1 / 1024)
    return {
        "ts": int(time.time()),
        "cpu_pct": round(100 * (new["cpu"][0] - old["cpu"][0]) / total, 1) if total else None,
        "cpu_w": scaled(rate(new["energy"], old["energy"], seconds, wrap), 1e-6),
        "cpu_temp": cpu_temp(), "load1": os.getloadavg()[0],
        "ram_used_mb": ram, "swap_used_mb": swap,
        "disk_read_kbs": kb("disk", 0), "disk_write_kbs": kb("disk", 1),
        "net_rx_kbs": kb("net", 0), "net_tx_kbs": kb("net", 1),
        "model": model, **gpu,
    }


def run():
    os.makedirs(os.path.dirname(DB), exist_ok=True)
    db, gpu, hz = connect(), Gpu(), os.sysconf("SC_CLK_TCK")
    wrap = read(RAPL / "max_energy_range_uj")
    wrap = int(wrap) if wrap else None
    stop = []
    signal.signal(signal.SIGTERM, lambda *_: stop.append(1))
    signal.signal(signal.SIGINT, lambda *_: stop.append(1))
    uptime = int(float(read("/proc/uptime").split()[0]))
    db.execute("INSERT INTO event VALUES (?, ?)", (int(time.time()), f"logger start, uptime {uptime} s"))
    db.commit()
    old, old_procs, old_procs_at = counters(), scan_processes(), time.monotonic()
    tick, due = 0, time.monotonic() + INTERVAL
    while not stop:
        time.sleep(max(0.0, min(1.0, due - time.monotonic())))
        if time.monotonic() < due:
            continue
        due = max(due + INTERVAL, time.monotonic())
        tick += 1
        new = counters()
        row = make_sample(new, old, gpu.read(), loaded_model(), wrap)
        old = new
        db.execute(f"INSERT OR REPLACE INTO sample ({','.join(COLUMNS)}) "
                   f"VALUES ({','.join('?' * len(COLUMNS))})", [row.get(c) for c in COLUMNS])
        wall = plug_reading(read(PLUG))
        if wall:  # the same reading seen twice is stored once
            db.execute("INSERT OR IGNORE INTO wall VALUES (?, 'plug', ?)", wall)
        if tick % PROCESS_EVERY == 0:
            procs, now = scan_processes(), time.monotonic()
            ranked = rank_processes(procs, old_procs, now - old_procs_at, hz)
            db.executemany("INSERT INTO process VALUES (?,?,?,?,?,?,?)",
                           [(row["ts"], *r) for r in ranked])
            old_procs, old_procs_at = procs, now
        db.commit()
    db.execute("INSERT INTO event VALUES (?, ?)", (int(time.time()), "logger stop"))
    db.commit()


def eur_per_month(watts, price):
    return watts / 1000 * HOURS_PER_MONTH * price


def state_of(gpu_pct, cpu_pct, model):
    if gpu_pct is not None and gpu_pct >= 20:
        return "GPU working"
    if cpu_pct is not None and cpu_pct >= 15:
        return "CPU working"
    if gpu_pct is None or cpu_pct is None:
        return "unknown load"
    return "idle, model loaded" if model else "idle, no model"


def summarize(db, since):
    """Per state: samples, CPU+GPU watts, wall readings within 30 s of a sample, wall watts.

    CPU+GPU watts average only samples where both sensors answered; None if there are none.
    """
    groups, times, states = {}, [], []
    for ts, cpu_w, gpu_w, gpu_pct, cpu_pct, model in db.execute(
            "SELECT ts, cpu_w, gpu_w, gpu_pct, cpu_pct, model FROM sample WHERE ts >= ? ORDER BY ts",
            (since,)):
        state = state_of(gpu_pct, cpu_pct, model)
        times.append(ts)
        states.append(state)
        group = groups.setdefault(state, {"n": 0, "parts": [], "wall": []})
        group["n"] += 1
        if cpu_w is not None and gpu_w is not None:
            group["parts"].append(cpu_w + gpu_w)
    for ts, watts in db.execute("SELECT ts, watts FROM wall WHERE ts >= ?", (since,)):
        at = bisect.bisect(times, ts)
        near = min(range(max(0, at - 1), min(len(times), at + 1)),
                   key=lambda i: abs(times[i] - ts), default=None)
        if near is not None and abs(times[near] - ts) <= 30:
            groups[states[near]]["wall"].append(watts)
    mean = lambda xs: sum(xs) / len(xs) if xs else None
    return {k: (g["n"], mean(g["parts"]), len(g["wall"]), mean(g["wall"]))
            for k, g in groups.items()}


def report(hours, price):
    db, since = connect(), time.time() - hours * 3600
    print(f"Last {hours:g} h, {price:.4f} EUR/kWh, "
          f"now {datetime.now(BERLIN):%Y-%m-%d %H:%M} Europe/Berlin")
    print(f"{'state':20}{'hours':>7}{'CPU+GPU W':>11}{'wall n':>8}{'wall W':>8}{'EUR/month':>11}")
    for state, (n, parts, wall_n, wall) in sorted(summarize(db, since).items()):
        cost = eur_per_month(wall, price) if wall is not None else None
        show = lambda value, width, digits: f"{'-':>{width}}" if value is None else f"{value:{width}.{digits}f}"
        print(f"{state:20}{n * INTERVAL / 3600:7.2f}{show(parts, 11, 1)}{wall_n:8d}"
              f"{show(wall, 8, 1)}{show(cost, 11, 2)}")
    print("EUR/month assumes the machine stays in that state all month.")


def main():
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("run")
    wall = sub.add_parser("wall")
    wall.add_argument("watts", type=float)
    wall.add_argument("--at", help="ISO time; without an offset it means Europe/Berlin")
    rep = sub.add_parser("report")
    rep.add_argument("--hours", type=float, default=24)
    rep.add_argument("--price", type=float, default=0.35)
    args = parser.parse_args()
    if args.command == "run":
        run()
    elif args.command == "wall":
        at = datetime.fromisoformat(args.at) if args.at else datetime.now(BERLIN)
        at = at if at.tzinfo else at.replace(tzinfo=BERLIN)
        db = connect()
        db.execute("INSERT OR REPLACE INTO wall VALUES (?, 'manual', ?)", (int(at.timestamp()), args.watts))
        db.commit()
        print(f"{args.watts:g} W at {at.astimezone(BERLIN):%Y-%m-%d %H:%M}")
    else:
        report(args.hours, args.price)


if __name__ == "__main__":
    main()
