"""Automated regression runner for fixtures and tracked Nerix samples."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from config.settings import EngineSettings
from core.analysis.validator import validate_source
from deobfuscation.passes import build_pipeline


@dataclass(slots=True)
class CaseResult:
    """Outcome for a single fixture or sample regression case."""

    case_id: str
    kind: str  # "fixture" | "sample"
    parsed_ok: bool = False
    transformed_ok: bool = False
    syntax_valid: bool = False
    matched_expected: bool | None = None
    change_count: int = 0
    unresolved_items: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)

    @property
    def passed(self) -> bool:
        base_ok = self.parsed_ok and self.transformed_ok and self.syntax_valid and not self.errors
        if self.matched_expected is False:
            return False
        return base_ok


@dataclass(slots=True)
class RegressionSummary:
    """Aggregate regression suite metrics."""

    cases: list[CaseResult] = field(default_factory=list)
    skipped_requested: list[str] = field(default_factory=list)

    @property
    def total_run(self) -> int:
        return len(self.cases)

    @property
    def passed_count(self) -> int:
        return sum(1 for c in self.cases if c.passed)

    @property
    def failed_count(self) -> int:
        return self.total_run - self.passed_count

    @property
    def all_passed(self) -> bool:
        return self.failed_count == 0

    def parse_rate(self) -> float:
        return (sum(1 for c in self.cases if c.parsed_ok) / self.total_run * 100.0) if self.total_run else 100.0

    def syntax_valid_rate(self) -> float:
        return (sum(1 for c in self.cases if c.syntax_valid) / self.total_run * 100.0) if self.total_run else 100.0


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _run_single_case(
    case_id: str,
    kind: str,
    input_path: Path,
    expected_path: Path | None = None,
    *,
    rename: bool = False,
) -> CaseResult:
    res = CaseResult(case_id=case_id, kind=kind)
    if not input_path.is_file():
        res.errors.append(f"Missing input file: {input_path}")
        return res

    source = input_path.read_text(encoding="utf-8")
    in_val = validate_source(source)
    if not in_val.valid:
        res.errors.extend(f"Input syntax error: {e}" for e in in_val.errors)
        return res
    res.parsed_ok = True

    try:
        pipeline = build_pipeline(settings=EngineSettings(rename_obfuscated_locals=rename))
        pipe_res = pipeline.run(source)
        res.transformed_ok = True
        res.syntax_valid = pipe_res.syntax_valid
        res.change_count = sum(r.change_count for r in pipe_res.pass_reports)
        for rep in pipe_res.pass_reports:
            res.unresolved_items.extend(rep.unresolved)
        if not pipe_res.syntax_valid:
            res.errors.extend(pipe_res.errors)

        if expected_path is not None and expected_path.is_file():
            expected_text = expected_path.read_text(encoding="utf-8").strip()
            actual_text = pipe_res.recovered_source.strip()
            res.matched_expected = (actual_text == expected_text)
            if not res.matched_expected:
                res.errors.append(f"Output differed from expected fixture {expected_path.name}")
    except Exception as exc:
        res.errors.append(f"Pipeline exception: {exc}")

    return res


def run_regression_suite(repo_root: Path) -> RegressionSummary:
    """Run regression checks over fixtures/ and received entries in sample_manifest.json."""
    summary = RegressionSummary()

    # 1. Fixtures
    fixtures_dir = repo_root / "fixtures"
    expected_dir = repo_root / "expected"
    if fixtures_dir.is_dir():
        for fx in sorted(fixtures_dir.glob("*.lua")):
            exp = expected_dir / fx.name
            use_rename = "rename" in fx.stem or "obfuscation" in fx.stem
            summary.cases.append(
                _run_single_case(
                    case_id=f"fixture:{fx.stem}",
                    kind="fixture",
                    input_path=fx,
                    expected_path=(exp if exp.is_file() else None),
                    rename=use_rename,
                )
            )

    # 2. Tracked samples from sample_manifest.json
    manifest_path = repo_root / "sample_manifest.json"
    if manifest_path.is_file():
        manifest: dict[str, Any] = json.loads(manifest_path.read_text(encoding="utf-8"))
        for entry in manifest.get("samples", []):
            sid = entry.get("sample_id", "UNKNOWN")
            status = entry.get("sample_status", "unknown")
            if status in ("requested", "pending"):
                summary.skipped_requested.append(sid)
                continue
            sample_rel = entry.get("sample_file")
            if not sample_rel:
                summary.cases.append(
                    CaseResult(
                        case_id=sid,
                        kind="sample",
                        errors=[f"Sample {sid} marked {status!r} but missing 'sample_file' path"],
                    )
                )
                continue
            sample_path = repo_root / sample_rel
            exp_rel = entry.get("expected_file")
            exp_path = (repo_root / exp_rel) if exp_rel else None
            summary.cases.append(
                _run_single_case(
                    case_id=sid,
                    kind="sample",
                    input_path=sample_path,
                    expected_path=exp_path,
                    rename=True,
                )
            )

    return summary


def format_regression_summary(summary: RegressionSummary) -> str:
    lines = [
        "Nerix Deobfuscator Regression Summary",
        f"  Executed cases:   {summary.total_run}",
        f"  Passed:           {summary.passed_count}",
        f"  Failed:           {summary.failed_count}",
        f"  Pending samples:  {len(summary.skipped_requested)} ({', '.join(summary.skipped_requested) or 'none'})",
        f"  Parse rate:       {summary.parse_rate():.1f}%",
        f"  Syntax validity:  {summary.syntax_valid_rate():.1f}%",
    ]
    for case in summary.cases:
        status = "PASS" if case.passed else "FAIL"
        lines.append(
            f"  [{status}] {case.case_id} (parsed={case.parsed_ok}, syntax_valid={case.syntax_valid}, changes={case.change_count})"
        )
        for err in case.errors:
            lines.append(f"         error: {err}")
    return "\n".join(lines)
