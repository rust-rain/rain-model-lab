#!/usr/bin/env python3
"""Read-only analyzer joining campaign phases.jsonl with power.db.

Computes steady-state averages per phase (discarding the first settle_s seconds),
monthly cost projections at two electricity tariffs, and OLS linear fits for
VRAM occupancy, GPU duty cycle, and CPU worker sweeps.
"""
from __future__ import annotations

import argparse
import bisect
import json
import math
import sqlite3
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import power_logger as pl

BERLIN = ZoneInfo("Europe/Berlin")
PLUG_JOIN_S = 30
DEFAULT_PRICE = 0.479
DEFAULT_ALT_PRICE = 0.35


def open_readonly(db_path: str | Path) -> sqlite3.Connection:
    uri = Path(db_path).resolve().as_uri() + "?mode=ro"
    db = sqlite3.connect(uri, uri=True, timeout=10)
    db.execute("PRAGMA query_only=ON")
    return db


def _mean(values: list[float]) -> float | None:
    return (sum(values) / len(values)) if values else None


def _round(value: float | None, digits: int = 2) -> float | None:
    return None if value is None else round(value, digits)


def linear_fit(xs: list[float], ys: list[float]) -> dict | None:
    """Ordinary least squares fit returning slope, intercept, R^2, and max |residual|."""
    if len(xs) != len(ys) or len(xs) < 2:
        return None
    n = len(xs)
    mx = sum(xs) / n
    my = sum(ys) / n
    sxx = sum((x - mx) ** 2 for x in xs)
    if sxx == 0.0:
        return None
    sxy = sum((x - mx) * (y - my) for x, y in zip(xs, ys))
    slope = sxy / sxx
    intercept = my - slope * mx
    residuals = [y - (slope * x + intercept) for x, y in zip(xs, ys)]
    ss_res = sum(r * r for r in residuals)
    ss_tot = sum((y - my) ** 2 for y in ys)
    r2 = 1.0 if ss_tot == 0.0 else 1.0 - (ss_res / ss_tot)
    return {
        "n": n,
        "slope": round(slope, 4),
        "intercept": round(intercept, 4),
        "r2": round(r2, 4),
        "max_abs_residual": round(max(abs(r) for r in residuals), 2),
    }


def _linearity_label(r2: float | None) -> str:
    if r2 is None:
        return "insufficient data"
    if r2 >= 0.95:
        return "linear"
    if r2 >= 0.85:
        return "moderately non-linear"
    return "clearly non-linear"


def load_phases(path: str | Path) -> list[dict]:
    phases: list[dict] = []
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        text = line.strip()
        if text:
            phases.append(json.loads(text))
    return phases


def build_report(
    phases: list[dict],
    db: sqlite3.Connection,
    price: float = DEFAULT_PRICE,
    alt_price: float = DEFAULT_ALT_PRICE,
    settle_s: float = 60.0,
) -> dict:
    phase_rows: list[dict] = []
    for p in phases:
        start_ts = int(p["start_ts"])
        end_ts = int(p["end_ts"])
        short_phase = (end_ts - start_ts) <= settle_s
        win_start = start_ts if short_phase else int(start_ts + settle_s)
        win_end = end_ts

        samples = db.execute(
            "SELECT ts, cpu_pct, cpu_w, gpu_pct, gpu_w, gpu_mem_mb, ram_used_mb, "
            "gpu_temp, cpu_temp FROM sample WHERE ts >= ? AND ts <= ? ORDER BY ts",
            (win_start, win_end),
        ).fetchall()
        walls = db.execute(
            "SELECT ts, watts FROM wall WHERE source = 'plug' AND watts IS NOT NULL "
            "AND ts >= ? AND ts <= ? ORDER BY ts",
            (win_start, win_end),
        ).fetchall()

        wall_vals = [w for _, w in walls]
        avg_wall = _mean(wall_vals)
        min_wall = min(wall_vals) if wall_vals else None
        max_wall = max(wall_vals) if wall_vals else None

        # Only average complete CPU+GPU pairs so missing sensors are never counted as 0.
        comp_samples = [(r[0], r[2] + r[4]) for r in samples if r[2] is not None and r[4] is not None]
        avg_comp = _mean([cw for _, cw in comp_samples])

        def _col_mean(idx: int) -> float | None:
            return _mean([r[idx] for r in samples if r[idx] is not None])

        # Time-join plug readings to the nearest complete CPU/GPU sample within PLUG_JOIN_S
        # so residual power only compares contemporaneous measurements.
        sample_ts = [r[0] for r in samples]
        matched_wall_n = 0
        if sample_ts:
            for ts, _w in walls:
                at = bisect.bisect_left(sample_ts, ts)
                cand = []
                if at > 0:
                    cand.append(sample_ts[at - 1])
                if at < len(sample_ts):
                    cand.append(sample_ts[at])
                if any(abs(c - ts) <= PLUG_JOIN_S for c in cand):
                    matched_wall_n += 1

        comp_ts = [c[0] for c in comp_samples]
        rest_pairs: list[float] = []
        if comp_ts:
            for ts, watts in walls:
                at = bisect.bisect_left(comp_ts, ts)
                if at <= 0:
                    near_idx = 0
                elif at >= len(comp_ts):
                    near_idx = len(comp_ts) - 1
                elif ts - comp_ts[at - 1] <= comp_ts[at] - ts:
                    near_idx = at - 1
                else:
                    near_idx = at
                if abs(comp_ts[near_idx] - ts) <= PLUG_JOIN_S:
                    rest_pairs.append(watts - comp_samples[near_idx][1])
        avg_rest = _mean(rest_pairs)

        row = {
            "name": p["name"],
            "block": p.get("block", ""),
            "kind": p.get("kind", ""),
            "status": p.get("status", "unknown"),
            "aborted_reason": p.get("aborted_reason"),
            "start_ts": start_ts,
            "end_ts": end_ts,
            "window_start_ts": win_start,
            "window_end_ts": win_end,
            "short_phase": short_phase,
            "duration_s": end_ts - start_ts,
            "sample_n": len(samples),
            "wall_n": len(walls),
            "matched_wall_n": matched_wall_n,
            "rest_pair_n": len(rest_pairs),
            "avg_wall_w": _round(avg_wall),
            "min_wall_w": _round(min_wall),
            "max_wall_w": _round(max_wall),
            "avg_cpu_w": _round(_col_mean(2)),
            "avg_gpu_w": _round(_col_mean(4)),
            "avg_cpu_gpu_w": _round(avg_comp),
            "avg_rest_w": _round(avg_rest),
            "avg_cpu_pct": _round(_col_mean(1), 1),
            "avg_gpu_pct": _round(_col_mean(3), 1),
            "avg_gpu_mem_mb": _round(_col_mean(5), 1),
            "avg_ram_used_mb": _round(_col_mean(6), 1),
            "avg_gpu_temp": _round(_col_mean(7), 1),
            "avg_cpu_temp": _round(_col_mean(8), 1),
            "max_gpu_temp": p.get("max_gpu_temp"),
            "max_cpu_temp": p.get("max_cpu_temp"),
            "eur_month_primary": _round(pl.eur_per_month(avg_wall, price), 2) if avg_wall is not None else None,
            "eur_month_alt": _round(pl.eur_per_month(avg_wall, alt_price), 2) if avg_wall is not None else None,
            "fraction": p.get("fraction"),
            "achieved_vram_mb": p.get("achieved_vram_mb"),
            "achieved_vram_pct": p.get("achieved_vram_pct"),
            "duty": p.get("duty"),
            "workers": p.get("workers"),
            "model": p.get("model"),
            "requests": p.get("requests"),
            "errors": p.get("errors"),
        }
        phase_rows.append(row)

    def _fit_group(kind: str, x_fn, comp_key: str) -> dict:
        pts = [r for r in phase_rows if r["kind"] == kind and r["status"] == "ok"]
        wall_xs, wall_ys = [], []
        comp_xs, comp_ys = [], []
        for r in pts:
            x = x_fn(r)
            if x is None:
                continue
            if r["avg_wall_w"] is not None:
                wall_xs.append(float(x))
                wall_ys.append(float(r["avg_wall_w"]))
            if r[comp_key] is not None:
                comp_xs.append(float(x))
                comp_ys.append(float(r[comp_key]))
        return {
            "x_label": kind,
            "points": len(wall_xs),
            "wall_w": linear_fit(wall_xs, wall_ys),
            comp_key.replace("avg_", ""): linear_fit(comp_xs, comp_ys),
        }

    linearity = {
        "vram_idle": _fit_group(
            "vram_idle",
            lambda r: r["achieved_vram_pct"] if r["achieved_vram_pct"] is not None else (
                r["fraction"] * 100.0 if r["fraction"] is not None else None
            ),
            "avg_gpu_w",
        ),
        "vram_active": _fit_group(
            "vram_active",
            lambda r: r["achieved_vram_pct"] if r["achieved_vram_pct"] is not None else (
                r["fraction"] * 100.0 if r["fraction"] is not None else None
            ),
            "avg_gpu_w",
        ),
        "gpu_duty": _fit_group(
            "gpu_duty",
            lambda r: (r["duty"] * 100.0) if r["duty"] is not None else None,
            "avg_gpu_w",
        ),
        "cpu_stress": _fit_group(
            "cpu_stress",
            lambda r: r["workers"],
            "avg_cpu_w",
        ),
    }

    return {
        "generated_ts": int(datetime.now().timestamp()),
        "price_primary": price,
        "price_alt": alt_price,
        "settle_s": settle_s,
        "phases": phase_rows,
        "linearity": linearity,
    }


def _fmt(v: float | None, digits: int = 1) -> str:
    return "–" if v is None else f"{v:.{digits}f}"


def _fmt_ts(ts: int) -> str:
    return datetime.fromtimestamp(ts, BERLIN).strftime("%Y-%m-%d %H:%M")


def render_markdown(report: dict) -> str:
    p1 = report["price_primary"]
    p2 = report["price_alt"]
    lines = [
        "# AI Home Server Power Load Campaign Report",
        "",
        f"Generated: {_fmt_ts(report['generated_ts'])} Europe/Berlin · "
        f"Settle discard: `{int(report['settle_s'])} s` · "
        f"Prices: `{p1:.3f}` / `{p2:.3f}` EUR/kWh",
        "",
        "## Phase Summary",
        "",
        f"| Phase | Blk | Status | Wall n | Wall W (min–max) | CPU W | GPU W | Rest W | GPU % | VRAM MiB | CPU % | GPU/CPU °C | EUR/mo ({p1:.3f}) | EUR/mo ({p2:.2f}) |",
        "| --- | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for r in report["phases"]:
        wall_str = "–" if r["avg_wall_w"] is None else (
            f"{r['avg_wall_w']:.1f} ({_fmt(r['min_wall_w'])}–{_fmt(r['max_wall_w'])})"
        )
        temp_str = f"{_fmt(r['avg_gpu_temp'], 0)}/{_fmt(r['avg_cpu_temp'], 0)}"
        if r["aborted_reason"]:
            status_str = f"{r['status']} ({r['aborted_reason']})"
        elif r.get("errors"):
            status_str = f"{r['status']} (errors={r['errors']})"
        else:
            status_str = r["status"]
        lines.append(
            f"| `{r['name']}` | {r['block']} | {status_str} | {r['wall_n']} | {wall_str} | "
            f"{_fmt(r['avg_cpu_w'])} | {_fmt(r['avg_gpu_w'])} | {_fmt(r['avg_rest_w'])} | "
            f"{_fmt(r['avg_gpu_pct'], 0)} | {_fmt(r['avg_gpu_mem_mb'], 0)} | {_fmt(r['avg_cpu_pct'], 0)} | "
            f"{temp_str} | {_fmt(r['eur_month_primary'], 2)} | {_fmt(r['eur_month_alt'], 2)} |"
        )

    lines.extend([
        "",
        "## Linearity Analysis (OLS)",
        "",
        "| Sweep | Metric | n | Slope (W/unit) | Intercept (W) | R² | Max \\|resid\\| (W) | Assessment |",
        "| --- | --- | ---: | ---: | ---: | ---: | ---: | --- |",
    ])
    for sweep_name, data in report["linearity"].items():
        for metric in ("wall_w", "gpu_w", "cpu_w"):
            fit = data.get(metric)
            if metric not in data:
                continue
            if fit is None:
                lines.append(f"| `{sweep_name}` | `{metric}` | 0 | – | – | – | – | insufficient data |")
            else:
                lines.append(
                    f"| `{sweep_name}` | `{metric}` | {fit['n']} | {fit['slope']:.4f} | "
                    f"{fit['intercept']:.2f} | {fit['r2']:.4f} | {fit['max_abs_residual']:.2f} | "
                    f"{_linearity_label(fit['r2'])} |"
                )

    lines.extend([
        "",
        "Notes:",
        "- EUR/mo assumes the server stays continuously in that single phase (`W * 730.5 / 1000 * price`).",
        "- Missing sensor readings are excluded rather than treated as `0 W`.",
        "- `Rest W = avg_wall_w - avg_cpu_gpu_w` (mainboard, RAM, SSD, fans, pump, PSU loss).",
        "",
    ])
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("phases_jsonl", type=Path)
    parser.add_argument("--db", default=pl.DB)
    parser.add_argument("--price", type=float, default=DEFAULT_PRICE)
    parser.add_argument("--alt-price", type=float, default=DEFAULT_ALT_PRICE)
    parser.add_argument("--settle", type=float, default=60.0)
    parser.add_argument("--out-md", type=Path)
    parser.add_argument("--out-json", type=Path)
    args = parser.parse_args(argv)

    phases = load_phases(args.phases_jsonl)
    db = open_readonly(args.db)
    try:
        report = build_report(phases, db, price=args.price, alt_price=args.alt_price, settle_s=args.settle)
    finally:
        db.close()

    md = render_markdown(report)
    if args.out_json:
        args.out_json.write_text(json.dumps(report, indent=2, allow_nan=False), encoding="utf-8")
    if args.out_md:
        args.out_md.write_text(md, encoding="utf-8")
    else:
        print(md)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
