"""Smoke tests for the benchmark harness (benchmarks/).

These stay fast: they validate discovery, the worker contract, and report
schema against a tiny fixture without running the heavy N-samples.
"""

from __future__ import annotations

import json
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BENCH = ROOT / "benchmarks"


class TestBenchmarkHarness(unittest.TestCase):
    def test_worker_measures_fixture(self) -> None:
        out = subprocess.run(
            [
                sys.executable,
                str(BENCH / "worker.py"),
                "--root",
                str(ROOT),
                "--input",
                str(ROOT / "fixtures" / "static_obfuscation_patterns.lua"),
                "--analysis-mode",
                "standard",
            ],
            capture_output=True,
            text=True,
            timeout=300,
        )
        self.assertEqual(out.returncode, 0, out.stderr)
        payload = json.loads(out.stdout.strip().splitlines()[-1])
        self.assertGreater(payload["wall_time_s"], 0.0)
        self.assertGreater(payload["peak_rss_kb"], 0)
        self.assertGreater(payload["output_bytes"], 0)
        self.assertTrue(payload["syntax_valid"])
        self.assertIn("lexer", payload["stage_timings_s"])
        self.assertIn("parser", payload["stage_timings_s"])
        self.assertIn("pass:string_recovery", payload["stage_timings_s"])

    def test_run_benchmarks_discovers_cases(self) -> None:
        import importlib.util

        spec = importlib.util.spec_from_file_location("run_benchmarks", BENCH / "run_benchmarks.py")
        module = importlib.util.module_from_spec(spec)
        assert spec and spec.loader
        spec.loader.exec_module(module)
        cases = module._cases()
        kinds = {c["kind"] for c in cases}
        self.assertEqual(kinds, {"sample", "fixture", "synthetic"})
        sample_ids = {c["id"] for c in cases if c["kind"] == "sample"}
        self.assertEqual(sample_ids, {f"N00{i}" for i in range(1, 9)})
        self.assertTrue(any(c["id"].startswith("synthetic:") for c in cases))


if __name__ == "__main__":
    unittest.main()
