"""Structural, dialect, and obfuscation feature detector."""

from __future__ import annotations

import math
import re
from collections import Counter
from dataclasses import dataclass, field

from core.ast.nodes import (
    BinaryExpr,
    CallExpr,
    Chunk,
    FunctionExpr,
    IdentifierExpr,
    IfStmt,
    LocalName,
    NodeVisitor,
    NumberLiteral,
    RepeatStmt,
    StringLiteral,
    TableConstructorExpr,
    WhileStmt,
)
from core.lexer.lexer import LexResult

_CONFUSING_IDENT_RE = re.compile(r"^([Il1O0]{4,}|_0x[0-9a-fA-F]+|[a-zA-Z]_[0-9a-fA-F]{4,}|_{2,}[0-9]+)$")


@dataclass(slots=True)
class StructuralMetrics:
    """Quantitative measurements extracted from tokens and AST."""

    line_count: int = 0
    char_count: int = 0
    token_count: int = 0
    comment_count: int = 0
    string_count: int = 0
    max_string_bytes: int = 0
    escaped_string_count: int = 0
    number_count: int = 0
    table_count: int = 0
    max_table_fields: int = 0
    function_count: int = 0
    iife_count: int = 0
    while_count: int = 0
    repeat_count: int = 0
    max_if_elseif_chain: int = 0
    max_nesting_depth: int = 0
    unique_identifiers: int = 0
    confusing_identifier_count: int = 0
    shannon_entropy: float = 0.0


@dataclass(slots=True)
class DetectionReport:
    """Distinguishes confirmed syntactic findings from heuristic obfuscation indicators."""

    dialect_classification: str  # "Luau" | "Lua 5.3/5.4" | "Lua 5.2+" | "Lua 5.1+ / Luau compatible"
    confirmed_features: list[str] = field(default_factory=list)
    heuristic_indicators: list[str] = field(default_factory=list)
    unsupported_features: list[str] = field(default_factory=list)
    metrics: StructuralMetrics = field(default_factory=StructuralMetrics)


def _shannon_entropy(text: str) -> float:
    if not text:
        return 0.0
    counts = Counter(text)
    total = len(text)
    return -sum((c / total) * math.log2(c / total) for c in counts.values())


class _ASTMetricCollector(NodeVisitor):
    def __init__(self) -> None:
        self.metrics = StructuralMetrics()
        self.identifiers: set[str] = set()
        self._depth = 0

    def _enter(self) -> None:
        self._depth += 1
        if self._depth > self.metrics.max_nesting_depth:
            self.metrics.max_nesting_depth = self._depth

    def _exit(self) -> None:
        self._depth -= 1

    def visit_StringLiteral(self, node: StringLiteral) -> None:
        self.metrics.string_count += 1
        self.metrics.max_string_bytes = max(self.metrics.max_string_bytes, len(node.raw_bytes))
        if "\\" in node.raw_text:
            self.metrics.escaped_string_count += 1

    def visit_NumberLiteral(self, node: NumberLiteral) -> None:
        self.metrics.number_count += 1

    def visit_IdentifierExpr(self, node: IdentifierExpr) -> None:
        self.identifiers.add(node.name)

    def visit_LocalName(self, node: LocalName) -> None:
        self.identifiers.add(node.name)

    def visit_TableConstructorExpr(self, node: TableConstructorExpr) -> None:
        self.metrics.table_count += 1
        self.metrics.max_table_fields = max(self.metrics.max_table_fields, len(node.fields))
        self._enter()
        self.generic_visit(node)
        self._exit()

    def visit_FunctionExpr(self, node: FunctionExpr) -> None:
        self.metrics.function_count += 1
        self._enter()
        self.generic_visit(node)
        self._exit()

    def visit_FunctionDeclStmt(self, node) -> None:
        self.metrics.function_count += 1
        self._enter()
        self.generic_visit(node)
        self._exit()

    def visit_CallExpr(self, node: CallExpr) -> None:
        # Detect immediate-invoked function expression: (function(...) ... end)(...)
        callee = node.callee
        from core.ast.nodes import ParenExpr

        while isinstance(callee, ParenExpr):
            callee = callee.expr
        if isinstance(callee, FunctionExpr):
            self.metrics.iife_count += 1
        self.generic_visit(node)

    def visit_WhileStmt(self, node: WhileStmt) -> None:
        self.metrics.while_count += 1
        self._enter()
        self.generic_visit(node)
        self._exit()

    def visit_RepeatStmt(self, node: RepeatStmt) -> None:
        self.metrics.repeat_count += 1
        self._enter()
        self.generic_visit(node)
        self._exit()

    def visit_IfStmt(self, node: IfStmt) -> None:
        self.metrics.max_if_elseif_chain = max(self.metrics.max_if_elseif_chain, len(node.clauses))
        self._enter()
        self.generic_visit(node)
        self._exit()

    def visit_BinaryExpr(self, node: BinaryExpr) -> None:
        self.generic_visit(node)


class StructuralDetector:
    """Analyzes tokens and AST to determine dialect, obfuscation signals, and complexity."""

    def detect(self, source: str, lex_result: LexResult, chunk: Chunk, dialect_hints: set[str]) -> DetectionReport:
        collector = _ASTMetricCollector()
        collector.visit(chunk)
        m = collector.metrics
        m.line_count = source.count("\n") + (1 if source else 0)
        m.char_count = len(source)
        m.token_count = max(0, len(lex_result.tokens) - 1)  # exclude EOF
        m.comment_count = len(lex_result.comments)
        m.unique_identifiers = len(collector.identifiers)
        m.confusing_identifier_count = sum(1 for name in collector.identifiers if _CONFUSING_IDENT_RE.match(name))
        m.shannon_entropy = round(_shannon_entropy(source), 3)

        all_hints = set(lex_result.dialect_hints) | set(dialect_hints)
        confirmed: list[str] = sorted(all_hints)

        luau_markers = {
            "luau_compound_assign",
            "luau_continue",
            "luau_type_annotation",
            "luau_type_alias",
            "luau_type_cast",
            "luau_generics",
            "luau_interp_string",
            "luau_if_expr",
            "luau_attribute",
            "luau_binary_literal",
            "luau_digit_separator",
        }
        if all_hints & luau_markers:
            dialect = "Luau"
        elif "lua53_bitwise" in all_hints:
            dialect = "Lua 5.3/5.4"
        elif "lua52_goto" in all_hints:
            dialect = "Lua 5.2+"
        else:
            dialect = "Lua 5.1+ / Luau compatible"

        heuristics: list[str] = []
        if m.iife_count > 0:
            heuristics.append(f"iife_wrapper_detected (count={m.iife_count})")
        if m.max_string_bytes >= 512:
            heuristics.append(f"large_string_literal (max_bytes={m.max_string_bytes})")
        if m.escaped_string_count >= 5:
            heuristics.append(f"escaped_strings (count={m.escaped_string_count})")
        if m.max_table_fields >= 64:
            heuristics.append(f"large_table_literal (max_fields={m.max_table_fields})")
        if m.max_if_elseif_chain >= 8:
            heuristics.append(f"large_branch_dispatcher_candidate (max_clauses={m.max_if_elseif_chain})")
        if m.confusing_identifier_count >= 3:
            heuristics.append(f"obfuscated_identifier_names (count={m.confusing_identifier_count})")
        if m.line_count <= 5 and m.token_count >= 150:
            heuristics.append("minified_single_or_few_line_layout")

        return DetectionReport(
            dialect_classification=dialect,
            confirmed_features=confirmed,
            heuristic_indicators=heuristics,
            unsupported_features=[],
            metrics=m,
        )


def detect_structure(source: str, lex_result: LexResult, chunk: Chunk, dialect_hints: set[str]) -> DetectionReport:
    """Convenience function to run structural detection."""
    return StructuralDetector().detect(source, lex_result, chunk, dialect_hints)
