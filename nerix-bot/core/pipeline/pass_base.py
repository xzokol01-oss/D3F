"""Pipeline context, pass base class, and structured per-pass reporting."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any

from config.settings import EngineSettings
from core.analysis.detector import DetectionReport
from core.analysis.scope import ScopeAnalysisResult
from core.analysis.validator import SyntaxValidationResult
from core.ast.nodes import Chunk
from core.intermediate.cfg import ControlFlowGraph
from core.lexer.lexer import LexResult


@dataclass(slots=True)
class PassReport:
    """Explicit audit report emitted by each pipeline pass."""

    pass_name: str
    executed: bool = True
    detected: list[str] = field(default_factory=list)
    changed: list[str] = field(default_factory=list)
    change_count: int = 0
    unresolved: list[str] = field(default_factory=list)
    verified: bool = True
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass(slots=True)
class PipelineContext:
    """Shared mutable state across pipeline passes, preserving original input."""

    original_source: str
    settings: EngineSettings
    lex_result: LexResult
    chunk: Chunk
    dialect_hints: set[str]
    detection: DetectionReport | None = None
    nerix_fingerprint: dict[str, Any] = field(default_factory=dict)
    anti_tamper_summary: dict[str, Any] = field(default_factory=dict)
    anti_tamper_source: str = ""
    scope: ScopeAnalysisResult | None = None
    cfg: ControlFlowGraph | None = None
    syntax_validation: SyntaxValidationResult | None = None
    reports: list[PassReport] = field(default_factory=list)
    output_source: str = ""


class AnalysisPass(ABC):
    """Base class for all static analysis and transformation passes."""

    name: str = "unnamed_pass"
    depends_on: tuple[str, ...] = ()

    @abstractmethod
    def run(self, ctx: PipelineContext, options: dict[str, Any]) -> PassReport:
        """Execute pass against PipelineContext and return a PassReport."""
