"""Regression test integration across fixtures and sample_manifest.json."""

from __future__ import annotations

import unittest
from pathlib import Path

from regression.runner import format_regression_summary, run_regression_suite


class TestRegressionSuite(unittest.TestCase):
    def test_all_fixtures_and_samples_pass_regression(self) -> None:
        root = Path(__file__).resolve().parent.parent
        summary = run_regression_suite(root)
        self.assertGreaterEqual(summary.total_run, 3)
        self.assertTrue(summary.all_passed, format_regression_summary(summary))


if __name__ == "__main__":
    unittest.main()
