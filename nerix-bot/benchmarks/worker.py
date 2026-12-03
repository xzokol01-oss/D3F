#!/usr/bin/env python3
"""Benchmark worker: run the deobfuscation pipeline once against one input file.

Executed as a subprocess by ``run_benchmarks.py`` so that peak-memory
measurements (``resource.ru_maxrss``) reflect a fresh process. Prints a single
JSON object on stdout with stage timings, wall time, memory, output size and
correctness signals. Never consults expected outputs to influence the run.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import resource
import sys
import time
from pathlib import Path


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", required=True, help="Repository root to import from")
    ap.add_argument("--input", required=True, help="Input Lua/Luau file")
    ap.add_argument("--expected", default=None, help="Optional golden expected output")
    ap.add_argument("--benchmark-version", default="v2")
    ap.add_argument("--analysis-mode", choices=["standard", "deep"], default="standard")
    args = ap.parse_args()

    root = Path(args.root).resolve()
    sys.path.insert(0, str(root))

    from config.settings import EngineSettings  # noqa: E402
    from deobfuscation.passes import build_pipeline  # noqa: E402

    input_path = Path(args.input)
    source = input_path.read_text(encoding="utf-8")

    settings = EngineSettings(collect_timing=True, analysis_mode=args.analysis_mode)
    if args.analysis_mode == "deep":
        settings.max_minilua_steps = 240_000_000
    pipeline = build_pipeline(settings=settings)

    t0 = time.perf_counter()
    result = pipeline.run(source)
    wall = time.perf_counter() - t0

    recovered = result.recovered_source
    out_hash = hashlib.sha256(recovered.encode("utf-8")).hexdigest()

    expected_match = None
    if args.expected:
        exp_path = Path(args.expected)
        if exp_path.is_file():
            expected_match = exp_path.read_text(encoding="utf-8").strip() == recovered.strip()

    peak_rss_kb = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss

    payload = {
        "input_bytes": len(source.encode("utf-8")),
        "input_lines": source.count("\n") + 1,
        "wall_time_s": wall,
        "stage_timings_s": dict(result.stage_timings),
        "peak_rss_kb": peak_rss_kb,
        "output_bytes": len(recovered.encode("utf-8")),
        "output_sha256": out_hash,
        "syntax_valid": result.syntax_valid,
        "errors": list(result.errors),
        "expected_match": expected_match,
        "benchmark_version": args.benchmark_version,
        "analysis_mode": args.analysis_mode,
        "passes": [
            {
                "name": r.pass_name,
                "executed": r.executed,
                "change_count": r.change_count,
                "verified": r.verified,
            }
            for r in result.pass_reports
        ],
    }
    sys.stdout.write(json.dumps(payload) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
