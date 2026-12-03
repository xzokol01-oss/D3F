#!/usr/bin/env python3
"""Repeatable benchmark runner for the Nerix Deobfuscator pipeline.

Spawns ``benchmarks/worker.py`` in a fresh subprocess per measurement, collects
wall time, per-stage timings, peak RSS, output size/hash and correctness
signals, then aggregates median / min / max / stdev across repetitions.

Usage:
    python3 benchmarks/run_benchmarks.py [--reps N] [--samples-only|--quick]
                                         [--out performance_report.json]
                                         [--label baseline]
"""

from __future__ import annotations

import argparse
import json
import math
import statistics
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WORKER = Path(__file__).resolve().parent / "worker.py"
REPORT_VERSION = "nerix-bench-2"


def _cases() -> list[dict]:
    cases: list[dict] = []
    for p in sorted((ROOT / "samples").glob("N*.lua")):
        expected = ROOT / "expected" / p.name
        cases.append(
            {
                "id": p.stem,
                "kind": "sample",
                "input": str(p),
                "expected": str(expected) if expected.is_file() else None,
            }
        )
    for p in sorted((ROOT / "fixtures").glob("*.lua")):
        expected = ROOT / "expected" / p.name if (ROOT / "expected" / p.name).is_file() else None
        cases.append({"id": f"fixture:{p.stem}", "kind": "fixture", "input": str(p), "expected": expected})
    for p in sorted((ROOT / "benchmarks" / "synthetic").glob("*.lua")):
        cases.append({"id": f"synthetic:{p.stem}", "kind": "synthetic", "input": str(p), "expected": None})
    return cases


def _run_worker(case: dict, timeout: int) -> dict:
    cmd = [
        sys.executable,
        str(WORKER),
        "--root",
        str(ROOT),
        "--input",
        case["input"],
        "--benchmark-version",
        REPORT_VERSION,
    ]
    if case.get("expected"):
        cmd += ["--expected", case["expected"]]
    cmd += ["--analysis-mode", case.get("analysis_mode", "standard")]
    out = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    if out.returncode != 0:
        return {
            "error": (out.stderr or out.stdout or "worker failed").strip()[-2000:],
            "wall_time_s": None,
        }
    return json.loads(out.stdout.strip().splitlines()[-1])


def _median(xs: list[float]) -> float:
    return statistics.median(xs) if xs else float("nan")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--reps", type=int, default=None, help="Repetitions (default: 3 small / 2 samples)")
    ap.add_argument("--quick", action="store_true", help="Only fixtures + synthetics, skip N-samples")
    ap.add_argument("--samples-only", action="store_true", help="Only N001-N008")
    ap.add_argument("--out", default=str(ROOT / "performance_report.json"))
    ap.add_argument("--label", default="run")
    ap.add_argument("--timeout", type=int, default=1800)
    ap.add_argument("--analysis-mode", choices=["standard", "deep"], default="standard")
    args = ap.parse_args()

    cases = _cases()
    for c in cases:
        c["analysis_mode"] = args.analysis_mode
    if args.quick:
        cases = [c for c in cases if c["kind"] != "sample"]
    if args.samples_only:
        cases = [c for c in cases if c["kind"] == "sample"]

    results: list[dict] = []
    t_start = time.time()
    for case in cases:
        default_reps = 2 if case["kind"] == "sample" else 3
        reps = args.reps or default_reps
        runs: list[dict] = []
        for attempt in range(reps):
            print(f"[bench] {case['id']} run {attempt + 1}/{reps} ...", flush=True)
            runs.append(_run_worker(case, args.timeout))
        ok_runs = [r for r in runs if r.get("wall_time_s") is not None]
        if not ok_runs:
            results.append({**case, "error": runs[0].get("error"), "runs": runs})
            continue
        times = [r["wall_time_s"] for r in ok_runs]
        stage_names = sorted({k for r in ok_runs for k in r.get("stage_timings_s", {})})
        stage_medians = {
            name: _median([r["stage_timings_s"].get(name, 0.0) for r in ok_runs]) for name in stage_names
        }
        mems = [r["peak_rss_kb"] for r in ok_runs if r.get("peak_rss_kb")]
        entry = {
            "sample_id": case["id"],
            "kind": case["kind"],
            "analysis_mode": case.get("analysis_mode", "standard"),
            "input_size_bytes": ok_runs[0]["input_bytes"],
            "input_lines": ok_runs[0]["input_lines"],
            "total_time_median_s": _median(times),
            "total_time_min_s": min(times),
            "total_time_max_s": max(times),
            "total_time_stdev_s": (statistics.stdev(times) if len(times) > 1 else 0.0),
            "per_stage_time_median_s": stage_medians,
            "peak_memory_kb_median": _median(mems),
            "peak_memory_kb_max": max(mems),
            "output_size_bytes": ok_runs[0]["output_bytes"],
            "syntax_validation": all(r["syntax_valid"] for r in ok_runs),
            "expected_match": (
                all(r["expected_match"] for r in ok_runs if r.get("expected_match") is not None)
                if any(r.get("expected_match") is not None for r in ok_runs)
                else None
            ),
            "output_sha256": ok_runs[0]["output_sha256"],
            "recovery_status": "ok" if all(r["syntax_valid"] for r in ok_runs) else "syntax_invalid",
            "benchmark_version": REPORT_VERSION,
            "reps": len(ok_runs),
        }
        results.append(entry)
        print(
            f"[bench] {case['id']}: median={entry['total_time_median_s']:.3f}s "
            f"min={entry['total_time_min_s']:.3f}s max={entry['total_time_max_s']:.3f}s",
            flush=True,
        )

    total_time = sum(r.get("total_time_median_s", 0.0) for r in results)
    report = {
        "label": args.label,
        "analysis_mode": args.analysis_mode,
        "benchmark_version": REPORT_VERSION,
        "generated_unix": time.time(),
        "wall_clock_total_s": time.time() - t_start,
        "total_median_time_sum_s": total_time,
        "cases": results,
    }
    out_path = Path(args.out)
    out_path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(f"[bench] wrote {out_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
