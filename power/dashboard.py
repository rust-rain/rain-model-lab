#!/usr/bin/env python3
"""Small read-only web dashboard for the AI home server power log.

Serves power/dashboard.html and GET /api/data?hours=N on 127.0.0.1:8780.
The SQLite database is opened read-only (mode=ro); this process never writes.
"""
import bisect
import json
import math
import os
import sqlite3
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import power_logger as pl

HOST = "127.0.0.1"
PORT = int(os.environ.get("DASHBOARD_PORT", "8780"))
PRICE = float(os.environ.get("ELECTRICITY_PRICE", "0.35"))
HTML_PATH = Path(__file__).with_name("dashboard.html")

VALID_HOURS = (1, 6, 24, 72, 168, 720)
# Equal-width buckets, at most about 300 per chart, chosen so that the 30 s plug
# interval still puts readings into most buckets for the short periods.
BUCKET_STEPS = {1: 60, 6: 120, 24: 300, 72: 900, 168: 3600, 720: 10800}
MAX_GAP = 120           # seconds; longer interval between plug readings is a gap
PLUG_JOIN = 30          # seconds; same join radius as power_logger.summarize
TOP_PROCESSES = 8

SAMPLE_COLUMNS = (
    "ts", "cpu_pct", "cpu_w", "cpu_temp", "load1", "ram_used_mb", "swap_used_mb",
    "disk_read_kbs", "disk_write_kbs", "net_rx_kbs", "net_tx_kbs",
    "gpu_w", "gpu_pct", "gpu_mem_mb", "gpu_temp", "gpu_pstate", "model",
)


def _round(value, digits=2):
    return None if value is None else round(value, digits)


def bucket_step(hours):
    if hours in BUCKET_STEPS:
        return BUCKET_STEPS[hours]
    span = hours * 3600
    return max(1, math.ceil(span / 300))


def parse_hours(query):
    """Strictly parse the hours query parameter; raise ValueError otherwise."""
    params = parse_qs(query, keep_blank_values=True)
    values = params.get("hours")
    if not values or len(values) != 1:
        raise ValueError("missing or repeated hours")
    raw = values[0]
    if raw not in {str(h) for h in VALID_HOURS}:
        raise ValueError("hours not allowed")
    return int(raw)


def open_readonly(path):
    """Open the SQLite file read-only. A new connection is made per request."""
    uri = Path(path).resolve().as_uri() + "?mode=ro"
    db = sqlite3.connect(uri, uri=True, timeout=5)
    db.execute("PRAGMA query_only=ON")
    return db


def build_data(db, now, hours, price):
    """Build the dashboard payload from an open database connection.

    Pure with respect to the database: it only runs SELECT statements.
    """
    if hours not in VALID_HOURS:
        raise ValueError("hours not allowed")
    now_int = int(now)
    span = hours * 3600
    start = now_int - span
    step = bucket_step(hours)
    count = math.ceil(span / step)

    buckets = [
        {
            "t": start + i * step,
            "wall_w": None,
            "cpu_w": None,
            "gpu_w": None,
            "cpu_pct": None,
            "gpu_pct": None,
            "ram_used_mb": None,
            "gpu_mem_mb": None,
            "disk_kbs": None,
            "net_kbs": None,
        }
        for i in range(count)
    ]

    # System samples, aggregated per bucket in SQL.
    for row in db.execute(
            "SELECT MIN((ts - ?) / ?, ? - 1) AS b, AVG(cpu_w), AVG(gpu_w), "
            "AVG(cpu_pct), AVG(gpu_pct), AVG(ram_used_mb), AVG(gpu_mem_mb), "
            "AVG(CASE WHEN disk_read_kbs IS NULL AND disk_write_kbs IS NULL THEN NULL "
            "ELSE COALESCE(disk_read_kbs, 0) + COALESCE(disk_write_kbs, 0) END), "
            "AVG(CASE WHEN net_rx_kbs IS NULL AND net_tx_kbs IS NULL THEN NULL "
            "ELSE COALESCE(net_rx_kbs, 0) + COALESCE(net_tx_kbs, 0) END) "
            "FROM sample WHERE ts >= ? AND ts <= ? GROUP BY b",
            (start, step, count, start, now_int)):
        b = row[0]
        if 0 <= b < count:
            bucket = buckets[b]
            bucket["cpu_w"] = _round(row[1])
            bucket["gpu_w"] = _round(row[2])
            bucket["cpu_pct"] = _round(row[3])
            bucket["gpu_pct"] = _round(row[4])
            bucket["ram_used_mb"] = _round(row[5], 1)
            bucket["gpu_mem_mb"] = _round(row[6], 1)
            bucket["disk_kbs"] = _round(row[7])
            bucket["net_kbs"] = _round(row[8])

    # Wall power: plug readings only.
    for row in db.execute(
            "SELECT MIN((ts - ?) / ?, ? - 1) AS b, AVG(watts) FROM wall "
            "WHERE source = 'plug' AND watts IS NOT NULL AND ts >= ? AND ts <= ? "
            "GROUP BY b",
            (start, step, count, start, now_int)):
        b = row[0]
        if 0 <= b < count:
            buckets[b]["wall_w"] = _round(row[1])

    # Summary over plug readings in the window.
    avg_w, min_w, max_w = db.execute(
        "SELECT AVG(watts), MIN(watts), MAX(watts) FROM wall "
        "WHERE source = 'plug' AND watts IS NOT NULL AND ts >= ? AND ts <= ?",
        (start, now_int)).fetchone()
    sample_count = db.execute(
        "SELECT COUNT(*) FROM sample WHERE ts >= ? AND ts <= ?",
        (start, now_int)).fetchone()[0]

    plugs = db.execute(
        "SELECT ts, watts FROM wall WHERE source = 'plug' AND watts IS NOT NULL "
        "AND ts >= ? AND ts <= ? ORDER BY ts",
        (start, now_int)).fetchall()
    kwh = None if not plugs else 0.0
    if plugs:
        prev_ts, prev_w = plugs[0]
        for ts, watts in plugs[1:]:
            dt = ts - prev_ts
            if 0 < dt <= MAX_GAP:
                kwh += (prev_w + watts) / 2 * dt / 3_600_000
            prev_ts, prev_w = ts, watts
    kwh = _round(kwh, 6)
    cost = _round(kwh * price, 4) if kwh is not None else None
    month = _round(pl.eur_per_month(avg_w, price), 2) if avg_w is not None else None

    summary = {
        "avg_wall_w": _round(avg_w),
        "min_wall_w": _round(min_w),
        "max_wall_w": _round(max_w),
        "hours_logged": _round(sample_count * pl.INTERVAL / 3600, 4),
        "kwh": kwh,
        "cost_eur": cost,
        "eur_per_month": month,
    }

    # States from power_logger.state_of, with plug watts joined to the nearest
    # system sample (within 30 s) like power_logger.summarize does.
    times, states = [], []
    counts = {}
    comp_sum, comp_n = {}, {}
    state_of = pl.state_of
    for ts, gpu_pct, cpu_pct, model, cpu_w, gpu_w in db.execute(
            "SELECT ts, gpu_pct, cpu_pct, model, cpu_w, gpu_w FROM sample "
            "WHERE ts >= ? AND ts <= ? ORDER BY ts",
            (start, now_int)):
        state = state_of(gpu_pct, cpu_pct, model)
        times.append(ts)
        states.append(state)
        counts[state] = counts.get(state, 0) + 1
        if cpu_w is not None and gpu_w is not None:
            comp_sum[state] = comp_sum.get(state, 0.0) + cpu_w + gpu_w
            comp_n[state] = comp_n.get(state, 0) + 1

    wall_sum, wall_n = {}, {}
    if times:
        bisect_left = bisect.bisect_left
        for ts, watts in plugs:
            at = bisect_left(times, ts)
            if at <= 0:
                near = 0
            elif at >= len(times):
                near = len(times) - 1
            elif ts - times[at - 1] <= times[at] - ts:
                near = at - 1
            else:
                near = at
            if abs(times[near] - ts) <= PLUG_JOIN:
                state = states[near]
                wall_sum[state] = wall_sum.get(state, 0.0) + watts
                wall_n[state] = wall_n.get(state, 0) + 1

    state_rows = {}
    for state, n in counts.items():
        avg = wall_sum[state] / wall_n[state] if wall_n.get(state) else None
        comp_avg = comp_sum[state] / comp_n[state] if comp_n.get(state) else None
        rest_avg = (avg - comp_avg) if (avg is not None and comp_avg is not None) else None
        state_rows[state] = {
            "hours": _round(n * pl.INTERVAL / 3600, 4),
            "avg_wall_w": _round(avg),
            "avg_cpu_gpu_w": _round(comp_avg),
            "avg_rest_w": _round(rest_avg),
            "eur_per_month": _round(pl.eur_per_month(avg, price), 2)
            if avg is not None else None,
        }
    states_sorted = dict(sorted(state_rows.items(), key=lambda item: -item[1]["hours"]))

    # Most active process groups by average CPU over all logged minutes. The logger
    # keeps only the top programs of each minute, so a missing row counts as 0;
    # averaging only the present rows would make a short burst look constant.
    # Kernel worker threads are left out: their names change and explain nothing.
    minutes = db.execute("SELECT COUNT(DISTINCT ts) FROM process WHERE ts >= ? AND ts <= ?",
                         (start, now_int)).fetchone()[0]
    processes = []
    for name, unit, cpu_pct, rss_mb in db.execute(
            "SELECT name, unit, SUM(cpu_pct) / ? AS cpu, MAX(rss_mb) AS rss "
            "FROM process WHERE ts >= ? AND ts <= ? AND name NOT LIKE 'kworker/%' "
            "GROUP BY name, unit "
            "ORDER BY cpu DESC, rss DESC LIMIT ?",
            (float(minutes or 1), start, now_int, TOP_PROCESSES)):
        processes.append({
            "name": name,
            "unit": unit,
            "avg_cpu_pct": _round(cpu_pct, 1),
            "max_rss_mb": _round(rss_mb, 1),
        })

    # Newest values for the top card.
    row = db.execute(
        f"SELECT {', '.join(SAMPLE_COLUMNS)} FROM sample ORDER BY ts DESC LIMIT 1"
    ).fetchone()
    if row is not None:
        sample = dict(zip(SAMPLE_COLUMNS, row))
        sample_age = now - sample["ts"]
    else:
        sample = None
        sample_age = None
    plug = db.execute(
        "SELECT ts, watts FROM wall WHERE source = 'plug' AND watts IS NOT NULL "
        "ORDER BY ts DESC LIMIT 1").fetchone()
    if plug is not None:
        wall_w, wall_ts = plug[1], plug[0]
        wall_age = now - wall_ts
    else:
        wall_w = wall_ts = wall_age = None
    latest = {
        "sample": sample,
        "sample_age_s": sample_age,
        "wall_w": wall_w,
        "wall_ts": wall_ts,
        "wall_age_s": wall_age,
    }

    return {
        "now": now,
        "hours": hours,
        "price": price,
        "bucket_seconds": step,
        "latest": latest,
        "buckets": buckets,
        "summary": summary,
        "states": states_sorted,
        "processes": processes,
    }


class DashboardHandler(BaseHTTPRequestHandler):
    server_version = "PowerDashboard/1.0"

    def _send(self, status, body, content_type, include_body=True):
        data = body.encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        if include_body:
            self.wfile.write(data)

    def _not_found(self):
        self._send(404, "Nicht gefunden\n", "text/plain; charset=utf-8",
                   include_body=self.command != "HEAD")

    def do_GET(self):
        parsed = urlsplit(self.path)
        if parsed.path == "/":
            try:
                html = self.server.html_path.read_text(encoding="utf-8")
            except OSError:
                self._send(500, "Vorlage fehlt\n", "text/plain; charset=utf-8")
                return
            self._send(200, html, "text/html; charset=utf-8")
        elif parsed.path == "/api/data":
            try:
                hours = parse_hours(parsed.query)
            except ValueError:
                self._send(400, json.dumps(
                    {"error": "Ungültiger Zeitraum. Erlaubt: 1, 6, 24, 72, 168, 720."},
                    ensure_ascii=False), "application/json; charset=utf-8")
                return
            try:
                db = open_readonly(self.server.db_path)
                try:
                    data = build_data(db, time.time(), hours, self.server.price)
                finally:
                    db.close()
            except (sqlite3.Error, OSError):
                self._send(503, json.dumps(
                    {"error": "Datenbank nicht lesbar."}, ensure_ascii=False),
                    "application/json; charset=utf-8")
                return
            self._send(200, json.dumps(data, ensure_ascii=False, allow_nan=False),
                       "application/json; charset=utf-8")
        else:
            self._not_found()

    do_HEAD = do_POST = do_PUT = do_DELETE = do_PATCH = do_OPTIONS = _not_found


class DashboardServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True

    def __init__(self, address, db_path, price, html_path=HTML_PATH):
        self.db_path = str(db_path)
        self.price = float(price)
        self.html_path = Path(html_path)
        super().__init__(address, DashboardHandler)


def make_server(db_path, port=PORT, price=PRICE, host=HOST):
    return DashboardServer((host, port), db_path, price)


def main():
    server = make_server(pl.DB, PORT, PRICE)
    print(f"Dashboard: http://{HOST}:{PORT}/  Datenbank: {pl.DB}  "
          f"Preis: {PRICE:.2f} EUR/kWh", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
