"""Configurable deobfuscation and static analysis pipeline engine."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable

from config.pipeline_config import PipelineConfig, default_pipeline_config
from config.settings import EngineSettings
from core.analysis.validator import validate_source
from core.ast.nodes import Chunk, ast_to_dict
from core.intermediate.cfg import build_cfg, cfg_to_dict
from core.lexer.lexer import Lexer
from core.parser.parser import Parser
from core.pipeline.pass_base import AnalysisPass, PassReport, PipelineContext
from formatter.generator import generate_source


@dataclass(slots=True)
class PipelineResult:
    """Full output of running the deobfuscation pipeline."""

    original_source: str
    recovered_source: str
    chunk: Chunk
    context: PipelineContext
    pass_reports: list[PassReport]
    syntax_valid: bool
    errors: list[str] = field(default_factory=list)
    stage_timings: dict[str, float] = field(default_factory=dict)

    def ast_dict(self) -> dict[str, Any]:
        return ast_to_dict(self.chunk)

    def cfg_dict(self) -> dict[str, Any]:
        cfg = self.context.cfg or build_cfg(self.chunk)
        return cfg_to_dict(cfg)

    def to_report_dict(self) -> dict[str, Any]:
        det = self.context.detection
        return {
            "syntax_valid": self.syntax_valid,
            "analysis_mode": getattr(self.context.settings, "analysis_mode", "standard"),
            "errors": self.errors,
            "stage_timings": dict(self.stage_timings),
            "dialect": det.dialect_classification if det else "unknown",
            "confirmed_features": det.confirmed_features if det else [],
            "heuristic_indicators": det.heuristic_indicators if det else [],
            "unsupported_features": det.unsupported_features if det else [],
            "nerix_fingerprint": self.context.nerix_fingerprint,
            "anti_tamper": self.context.anti_tamper_summary,
            "metrics": (
                {
                    "line_count": det.metrics.line_count,
                    "token_count": det.metrics.token_count,
                    "string_count": det.metrics.string_count,
                    "number_count": det.metrics.number_count,
                    "table_count": det.metrics.table_count,
                    "function_count": det.metrics.function_count,
                    "iife_count": det.metrics.iife_count,
                    "max_nesting_depth": det.metrics.max_nesting_depth,
                    "shannon_entropy": det.metrics.shannon_entropy,
                }
                if det
                else {}
            ),
            "passes": [
                {
                    "name": r.pass_name,
                    "executed": r.executed,
                    "detected": r.detected,
                    "changed": r.changed,
                    "change_count": r.change_count,
                    "unresolved": r.unresolved,
                    "verified": r.verified,
                    "metadata": r.metadata,
                }
                for r in self.pass_reports
            ],
        }


class DeobfuscationPipeline:
    """Orchestrates modular analysis, safe static transformations, and validation."""

    def __init__(
        self,
        passes: dict[str, AnalysisPass],
        settings: EngineSettings | None = None,
        config: PipelineConfig | None = None,
    ) -> None:
        self.passes = passes
        self.settings = settings or EngineSettings()
        self.config = config or default_pipeline_config(
            enable_renaming=self.settings.rename_obfuscated_locals,
            keep_anti_tamper=self.settings.keep_anti_tamper,
            extract_anti_tamper=self.settings.extract_anti_tamper,
        )

    def run(
        self, source: str, *, progress: Callable[[str, float], None] | None = None,
    ) -> PipelineResult:
        import time as _time

        timings: dict[str, float] = {}
        collect = self.settings.collect_timing
        clock = _time.perf_counter

        def _mark(label: str, start: float, detail: str = "") -> None:
            elapsed = clock() - start
            if collect:
                timings[label] = timings.get(label, 0.0) + elapsed
            if progress is not None:
                progress(f"{label}: {detail}" if detail else label, elapsed)

        t0 = clock()
        lex_result = Lexer(source).tokenize()
        _mark("lexer", t0)
        t0 = clock()
        parser = Parser(lex_result.tokens, source=source, dialect_hints=lex_result.dialect_hints)
        chunk = parser.parse()
        _mark("parser", t0)

        ctx = PipelineContext(
            original_source=source,
            settings=self.settings,
            lex_result=lex_result,
            chunk=chunk,
            dialect_hints=set(parser.dialect_hints),
        )

        # Iterative simplification support: track passes that transform AST cleanly
        transform_passes = {
            "string_recovery",
            "constant_folding",
            "expression_simplification",
            "controlflow_analysis",
            "variable_analysis",
        }
        enabled_passes = [p for p in self.config.passes if p.enabled]

        def preserve_payload(pass_name: str) -> bool:
            return (
                not self.settings.optimize_vm_payload
                and ctx.nerix_fingerprint.get("nerix_version") == "NerixLua v1.1"
                and bool(ctx.anti_tamper_summary)
                and pass_name in {"constant_folding", "controlflow_analysis"}
            )

        # Execute passes in configured order (syntax_validation runs post-generation)
        for p_cfg in enabled_passes:
            if p_cfg.name == "syntax_validation":
                continue
            if preserve_payload(p_cfg.name):
                if progress is not None:
                    progress(f"pass:{p_cfg.name}: skipped (preserving decoded control flow)", 0.0)
                ctx.reports.append(PassReport(
                    pass_name=p_cfg.name, executed=False,
                    metadata={"reason": "preserve_decoded_payload_control_flow"},
                ))
                continue
            pass_obj = self.passes.get(p_cfg.name)
            if pass_obj is None:
                ctx.reports.append(
                    PassReport(
                        pass_name=p_cfg.name,
                        executed=False,
                        unresolved=[f"No registered pass named {p_cfg.name!r}"],
                        verified=False,
                    )
                )
                continue

            opts = dict(p_cfg.options)
            if p_cfg.name == "variable_analysis":
                opts["_allow_rename"] = False
            t0 = clock()
            report = pass_obj.run(ctx, opts)
            _mark(f"pass:{p_cfg.name}", t0, f"{report.change_count} changes")
            ctx.reports.append(report)

        # Bounded fixpoint refinement over enabled transform passes if first pass changed AST
        any_initial_changes = any(
            r.pass_name in transform_passes and r.change_count > 0 for r in ctx.reports
        )
        max_fixpoint = self.settings.max_fixpoint_iterations
        if getattr(self.settings, "analysis_mode", "standard") == "deep":
            max_fixpoint = max(max_fixpoint, 12)
        if any_initial_changes and max_fixpoint > 1:
            for round_idx in range(2, max_fixpoint + 1):
                round_changes = 0
                for p_cfg in enabled_passes:
                    if p_cfg.name not in transform_passes:
                        continue
                    if preserve_payload(p_cfg.name):
                        continue
                    pass_obj = self.passes.get(p_cfg.name)
                    if pass_obj is None:
                        continue
                    opts = dict(p_cfg.options)
                    if p_cfg.name == "variable_analysis":
                        opts["_allow_rename"] = False
                    t0 = clock()
                    r = pass_obj.run(ctx, opts)
                    _mark(
                        f"pass:{p_cfg.name}[fixpoint]", t0,
                        f"round {round_idx}, {r.change_count} changes",
                    )
                    if r.change_count > 0:
                        r.metadata["fixpoint_round"] = round_idx
                        ctx.reports.append(r)
                        round_changes += r.change_count
                if round_changes == 0:
                    break

        # Final variable renaming pass after fixpoint convergence (if enabled)
        if self.config.is_enabled("variable_analysis"):
            var_pass = self.passes.get("variable_analysis")
            if var_pass is not None:
                var_opts = dict(self.config.get_options("variable_analysis"))
                var_opts["_allow_rename"] = True
                t0 = clock()
                post_var = var_pass.run(ctx, var_opts)
                _mark("pass:variable_analysis[final]", t0, f"{post_var.change_count} changes")
                if post_var.change_count > 0:
                    post_var.metadata["post_fixpoint_rename"] = True
                    ctx.reports.append(post_var)

        # Generate recovered source
        t0 = clock()
        recovered_source = generate_source(ctx.chunk, settings=self.settings)
        _mark("codegen", t0)
        ctx.output_source = recovered_source

        # Always compute final CFG if not present
        if ctx.cfg is None:
            t0 = clock()
            ctx.cfg = build_cfg(ctx.chunk)
            _mark("cfg", t0)

        # Final syntax validation over generated output
        t0 = clock()
        val_res = validate_source(recovered_source)
        _mark("validate_output", t0)
        ctx.syntax_validation = val_res
        if self.config.is_enabled("syntax_validation"):
            val_pass = self.passes.get("syntax_validation")
            if val_pass is not None:
                t0 = clock()
                ctx.reports.append(val_pass.run(ctx, self.config.get_options("syntax_validation")))
                _mark("pass:syntax_validation", t0)

        return PipelineResult(
            original_source=source,
            recovered_source=recovered_source,
            chunk=ctx.chunk,
            context=ctx,
            pass_reports=ctx.reports,
            syntax_valid=val_res.valid,
            errors=list(val_res.errors),
            stage_timings=timings,
        )
