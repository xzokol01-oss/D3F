"""Core pipeline pass wrappers and default pipeline builder."""

from __future__ import annotations

from typing import Any

from config.pipeline_config import PipelineConfig, default_pipeline_config
from config.settings import EngineSettings
from core.analysis.detector import detect_structure
from core.analysis.scope import analyze_scopes
from core.pipeline.pass_base import AnalysisPass, PassReport, PipelineContext
from core.pipeline.pipeline import DeobfuscationPipeline
from deobfuscation.constants.folder import ConstantFoldingPass
from deobfuscation.controlflow.analyzer import ControlFlowAnalysisPass
from deobfuscation.expressions.simplifier import ExpressionSimplificationPass
from deobfuscation.nerix.fingerprint import NerixFingerprintPass
from deobfuscation.nerix.devirtualizer import NerixDevirtualizePass
from deobfuscation.strings.decoder import StringRecoveryPass
from deobfuscation.variables.analyzer import VariableAnalysisPass


class StructuralDetectionPass(AnalysisPass):
    """Detects Lua/Luau dialect markers, AST structural metrics, and obfuscation signals."""

    name = "structural_detection"

    def run(self, ctx: PipelineContext, options: dict[str, Any]) -> PassReport:
        report = detect_structure(ctx.original_source, ctx.lex_result, ctx.chunk, ctx.dialect_hints)
        ctx.detection = report
        detected = [f"dialect={report.dialect_classification}"]
        detected.extend(f"confirmed:{f}" for f in report.confirmed_features)
        detected.extend(f"heuristic:{h}" for h in report.heuristic_indicators)
        return PassReport(
            pass_name=self.name,
            executed=True,
            detected=detected,
            changed=[],
            change_count=0,
            unresolved=list(report.unsupported_features),
            verified=True,
        )


class ScopeAnalysisPass(AnalysisPass):
    """Builds lexical scopes, variable bindings, upvalues, and closure summaries."""

    name = "scope_analysis"

    def run(self, ctx: PipelineContext, options: dict[str, Any]) -> PassReport:
        scope = analyze_scopes(ctx.chunk)
        ctx.scope = scope
        upvalue_count = sum(1 for v in scope.variables.values() if v.is_upvalue)
        detected = [
            f"scopes={len(scope.scopes)}",
            f"functions={len(scope.functions)}",
            f"locals={len(scope.variables)}",
            f"upvalues={upvalue_count}",
        ]
        if scope.shadowed_builtins:
            detected.append(f"shadowed_builtins={','.join(sorted(scope.shadowed_builtins))}")
        return PassReport(
            pass_name=self.name,
            executed=True,
            detected=detected,
            changed=[],
            change_count=0,
            unresolved=[],
            verified=True,
        )


class SyntaxValidationPass(AnalysisPass):
    """Validates generated Lua/Luau output via re-lex, re-parse, and AST invariants."""

    name = "syntax_validation"

    def run(self, ctx: PipelineContext, options: dict[str, Any]) -> PassReport:
        val = ctx.syntax_validation
        if val is None:
            return PassReport(
                pass_name=self.name,
                executed=False,
                unresolved=["Syntax validation did not run"],
                verified=False,
            )
        return PassReport(
            pass_name=self.name,
            executed=True,
            detected=["syntax_valid=true" if val.valid else "syntax_valid=false"],
            changed=[],
            change_count=0,
            unresolved=list(val.errors),
            verified=val.valid,
        )


def build_default_passes() -> dict[str, AnalysisPass]:
    """Instantiate all built-in analysis and deobfuscation passes."""
    passes: list[AnalysisPass] = [
        StructuralDetectionPass(),
        NerixFingerprintPass(),
        NerixDevirtualizePass(),
        ScopeAnalysisPass(),
        StringRecoveryPass(),
        ConstantFoldingPass(),
        ExpressionSimplificationPass(),
        ControlFlowAnalysisPass(),
        VariableAnalysisPass(),
        SyntaxValidationPass(),
    ]
    return {p.name: p for p in passes}


def build_pipeline(
    settings: EngineSettings | None = None,
    config: PipelineConfig | None = None,
) -> DeobfuscationPipeline:
    """Create a configured DeobfuscationPipeline."""
    eng = settings or EngineSettings()
    cfg = config or default_pipeline_config(
        enable_renaming=eng.rename_obfuscated_locals,
        keep_anti_tamper=eng.keep_anti_tamper,
        extract_anti_tamper=eng.extract_anti_tamper,
    )
    return DeobfuscationPipeline(passes=build_default_passes(), settings=eng, config=cfg)
