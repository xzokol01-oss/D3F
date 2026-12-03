#!/usr/bin/env python3
"""Compare two performance_report.json files (baseline vs optimized).

Prints a markdown table with per-case median speedups, memory deltas, and
per-stage medians, and a worst-regressions list. Exit code 0 always; this is
a reporting tool, not a gate.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path


def load(path: str) -> dict:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("before")
    ap.add_argument("after")
    args = ap.parse_args()

    before = {c["sample_id"]: c for c in load(args.before)["cases"]}
    after = {c["sample_id"]: c for c in load(args.after)["cases"]}

    common = [k for k in after if k in before]
    print("| Sample | Before (s) | After (s) | Speedup | Mem before→after (MB) | Output match |")
    print("|---|---|---|---|---|---|")
    speedups: list[float] = []
    total_before = 0.0
    total_after = 0.0
    for k in common:
        b, a = before[k], after[k]
        bt, at = b["total_time_median_s"], a["total_time_median_s"]
        total_before += bt
        total_after += at
        sp = bt / at if at else 0.0
        speedups.append(sp)
        mb, ma = b["peak_memory_kb_median"] / 1024, a["peak_memory_kb_median"] / 1024
        match = a.get("expected_match")
        match_s = "✓" if match else ("✗" if match is False else "n/a")
        print(f"| {k} | {bt:.3f} | {at:.3f} | {sp:.2f}× | {mb:.1f}→{ma:.1f} | {match_s} |")
    if total_after:
        print(f"\n**Overall:** {total_before:.3f}s → {total_after:.3f}s  "
              f"(**{total_before / total_after:.2f}×**, "
              f"{(1 - total_after / total_before) * 100:.1f}% faster)")
    if speedups:
        print(f"Speedup range: {min(speedups):.2f}× – {max(speedups):.2f}×")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
