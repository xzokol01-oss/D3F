"""Command-line interface for Nerix Deobfuscator."""

from __future__ import annotations

import argparse
import json
import sys
from time import perf_counter
import traceback
from pathlib import Path

from config.pipeline_config import DEFAULT_PASS_ORDER, default_pipeline_config
from config.settings import DialectMode, EngineSettings
from core.analysis.validator import validate_source
from core.errors import DeobfuscatorError
from deobfuscation.passes import build_pipeline
from regression.runner import format_regression_summary, run_regression_suite


def _build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="nerix-deobf",
        description="Nerix Deobfuscator: Modular static analyzer & deobfuscator for Lua/Luau.",
    )
    parser.add_argument(
        "input",
        nargs="?",
        help="Path to the input Lua/Luau file.",
    )
    parser.add_argument(
        "-o",
        "--output",
        help="Write recovered Lua/Luau source to this path instead of stdout.",
    )
    parser.add_argument(
        "-v",
        "--verbose",
        action="store_true",
        help="Print detailed pass-by-pass analysis diagnostics to stderr.",
    )
    parser.add_argument(
        "--quiet",
        action="store_true",
        help="Hide progress and timing logs (errors are still reported).",
    )
    parser.add_argument(
        "--dialect",
        choices=[d.value for d in DialectMode],
        default=DialectMode.AUTO.value,
        help="Target dialect hint (default: auto).",
    )
    parser.add_argument(
        "--passes",
        help="Comma-separated list of passes to run exclusively.",
    )
    parser.add_argument(
        "--disable-pass",
        action="append",
        default=[],
        help="Disable a specific pass (may be passed multiple times).",
    )
    parser.add_argument(
        "--list-passes",
        action="store_true",
        help="List available pipeline passes in default order and exit.",
    )
    parser.add_argument(
        "--indent",
        type=int,
        default=4,
        help="Number of spaces per indentation level (default: 4).",
    )
    parser.add_argument(
        "--tabs",
        action="store_true",
        help="Use tab indentation instead of spaces.",
    )
    parser.add_argument(
        "--rename",
        action="store_true",
        help="Deterministically rename obfuscated local identifiers.",
    )
    parser.add_argument(
        "--keep-anti-tamper",
        action="store_true",
        help="Preserve Nerix's embedded anti-tamper self-test preamble in the output instead of stripping it.",
    )
    parser.add_argument(
        "--extract-anti-tamper",
        metavar="PATH",
        help="Extract Nerix's standalone deobfuscated anti-tamper Lua module to PATH.",
    )
    parser.add_argument(
        "--max-iterations",
        type=int,
        default=8,
        help="Maximum fixed-point simplification rounds (default: 8).",
    )
    parser.add_argument(
        "--optimize-vm-payload",
        action="store_true",
        help="Fold constants and remove constant branches in recovered v1.1 payloads (default: preserve decoded control flow).",
    )
    parser.add_argument(
        "--analysis-mode",
        choices=["standard", "deep"],
        default="standard",
        help="standard: balanced speed/recovery (default). deep: maximum recovery; raises fixpoint rounds and the MiniLua VM step budget.",
    )
    parser.add_argument(
        "--max-minilua-steps",
        type=int,
        default=None,
        help="Override the MiniLua VM step budget per devirtualization (default: 60,000,000; deep mode floor is unchanged).",
    )
    parser.add_argument(
        "--report",
        action="store_true",
        help="Print a JSON analysis report to stderr.",
    )
    parser.add_argument(
        "--report-json",
        help="Write the full JSON analysis report to a file.",
    )
    parser.add_argument(
        "--ast",
        action="store_true",
        help="Print the transformed AST as JSON to stderr.",
    )
    parser.add_argument(
        "--ast-json",
        help="Write the transformed AST JSON to a file.",
    )
    parser.add_argument(
        "--ir",
        action="store_true",
        help="Print the Control-Flow Graph (CFG) intermediate representation as JSON to stderr.",
    )
    parser.add_argument(
        "--ir-json",
        help="Write the CFG intermediate representation JSON to a file.",
    )
    parser.add_argument(
        "--validate-only",
        action="store_true",
        help="Validate input syntax and AST invariants without deobfuscating.",
    )
    parser.add_argument(
        "--run-regression",
        action="store_true",
        help="Run the fixture and sample regression suite and exit.",
    )
    parser.add_argument(
        "--debug",
        action="store_true",
        help="Include full stack traces and pass metadata on diagnostics.",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = _build_arg_parser()
    args = parser.parse_args(argv)

    if args.list_passes:
        print("Default pipeline passes:")
        for idx, name in enumerate(DEFAULT_PASS_ORDER, start=1):
            print(f"  {idx}. {name}")
        return 0

    if args.run_regression:
        root = Path(__file__).resolve().parent
        summary = run_regression_suite(root)
        print(format_regression_summary(summary))
        return 0 if summary.all_passed else 1

    if not args.input:
        parser.error("Input Lua/Luau file path is required (or use --list-passes / --run-regression).")

    input_path = Path(args.input)
    if not input_path.is_file():
        print(f"Error: input file not found: {input_path}", file=sys.stderr)
        return 2

    try:
        source = input_path.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        # Preserve raw byte files safely via latin-1 1:1 byte-to-codepoint mapping if binary escapes occur
        source = input_path.read_bytes().decode("latin-1")

    if args.validate_only:
        val = validate_source(source)
        if val.valid:
            print(f"OK: {input_path} is syntactically and structurally valid.")
            return 0
        print(f"INVALID: {input_path}", file=sys.stderr)
        for err in val.errors:
            print(f"  - {err}", file=sys.stderr)
        return 1

    started = perf_counter()

    def flow(message: str) -> None:
        if not args.quiet:
            print(f"[nerix] {message}", file=sys.stderr, flush=True)

    def progress(stage: str, elapsed: float) -> None:
        flow(f"{stage} ({elapsed:.3f}s)")

    flow(f"Deobfuscating {input_path}")
    only_passes = [p.strip() for p in args.passes.split(",") if p.strip()] if args.passes else None
    disabled = set(args.disable_pass or [])
    known = set(DEFAULT_PASS_ORDER)
    for bad in (disabled | set(only_passes or [])) - known:
        print(f"Error: unknown pipeline pass {bad!r}. Use --list-passes to inspect valid names.", file=sys.stderr)
        return 2

    if args.analysis_mode == "deep":
        default_steps = 240_000_000
    else:
        default_steps = 60_000_000
    settings = EngineSettings(
        dialect=DialectMode(args.dialect),
        indent_width=max(1, args.indent),
        use_tabs=args.tabs,
        rename_obfuscated_locals=args.rename,
        keep_anti_tamper=args.keep_anti_tamper,
        extract_anti_tamper=bool(args.extract_anti_tamper),
        max_fixpoint_iterations=max(1, args.max_iterations),
        verbose=args.verbose,
        debug=args.debug,
        analysis_mode=args.analysis_mode,
        max_minilua_steps=(args.max_minilua_steps if args.max_minilua_steps is not None else default_steps),
        optimize_vm_payload=args.optimize_vm_payload,
        collect_timing=True,
    )
    p_config = default_pipeline_config(
        enable_renaming=args.rename,
        keep_anti_tamper=args.keep_anti_tamper,
        extract_anti_tamper=bool(args.extract_anti_tamper),
        disabled_passes=disabled,
        only_passes=only_passes,
    )

    try:
        pipeline = build_pipeline(settings=settings, config=p_config)
        result = pipeline.run(source, progress=None if args.quiet else progress)
    except DeobfuscatorError as exc:
        print(f"Deobfuscation failed: {exc}", file=sys.stderr)
        flow(f"Failed after {perf_counter() - started:.3f}s")
        if args.debug:
            traceback.print_exc(file=sys.stderr)
        return 1
    except Exception as exc:  # pragma: no cover - defensive fallback
        print(f"Unexpected internal error: {exc}", file=sys.stderr)
        flow(f"Failed after {perf_counter() - started:.3f}s")
        if args.debug:
            traceback.print_exc(file=sys.stderr)
        return 1

    for report in result.pass_reports:
        if (report.pass_name == "nerix_devirtualize"
                and (report.metadata.get("error") or report.metadata.get("unknown_handlers"))):
            detail = report.metadata.get("error") or "; ".join(report.unresolved)
            print(f"Deobfuscation failed: {detail}", file=sys.stderr)
            flow(f"Failed after {perf_counter() - started:.3f}s")
            return 1

    if args.output:
        out_path = Path(args.output)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(result.recovered_source, encoding="utf-8")
        flow(f"Wrote recovered source to {out_path}")
    else:
        sys.stdout.write(result.recovered_source)

    if args.extract_anti_tamper:
        if not result.context.anti_tamper_source:
            print(
                f"Error: no Nerix embedded anti-tamper suite detected in {input_path}.",
                file=sys.stderr,
            )
            return 1
        at_path = Path(args.extract_anti_tamper)
        at_path.parent.mkdir(parents=True, exist_ok=True)
        at_path.write_text(result.context.anti_tamper_source, encoding="utf-8")
        flow(f"Extracted anti-tamper to {at_path}")

    if args.verbose:
        det = result.context.detection
        print("=== Nerix Deobfuscator Analysis ===", file=sys.stderr)
        if det:
            print(f"Dialect: {det.dialect_classification}", file=sys.stderr)
            print(f"Metrics: tokens={det.metrics.token_count}, strings={det.metrics.string_count}, funcs={det.metrics.function_count}, entropy={det.metrics.shannon_entropy}", file=sys.stderr)
        for rep in result.pass_reports:
            status = "VERIFIED" if rep.verified else "UNVERIFIED"
            print(f"[{rep.pass_name}] executed={rep.executed} changes={rep.change_count} ({status})", file=sys.stderr)
            for d in rep.detected:
                print(f"  detected: {d}", file=sys.stderr)
            for c in rep.changed:
                print(f"  changed:  {c}", file=sys.stderr)
            for u in rep.unresolved:
                print(f"  unresolved: {u}", file=sys.stderr)
            if args.debug and rep.metadata:
                print(f"  metadata: {json.dumps(rep.metadata)}", file=sys.stderr)

    if args.report or args.report_json:
        rep_json = json.dumps(result.to_report_dict(), indent=2)
        if args.report_json:
            Path(args.report_json).write_text(rep_json + "\n", encoding="utf-8")
        if args.report:
            print(rep_json, file=sys.stderr)

    if args.ast or args.ast_json:
        ast_json = json.dumps(result.ast_dict(), indent=2)
        if args.ast_json:
            Path(args.ast_json).write_text(ast_json + "\n", encoding="utf-8")
        if args.ast:
            print(ast_json, file=sys.stderr)

    if args.ir or args.ir_json:
        ir_json = json.dumps(result.cfg_dict(), indent=2)
        if args.ir_json:
            Path(args.ir_json).write_text(ir_json + "\n", encoding="utf-8")
        if args.ir:
            print(ir_json, file=sys.stderr)

    if not result.syntax_valid:
        print("Warning: recovered output failed syntax validation:", file=sys.stderr)
        for err in result.errors:
            print(f"  - {err}", file=sys.stderr)
        return 1

    flow(f"Done in {perf_counter() - started:.3f}s (output syntax verified)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
