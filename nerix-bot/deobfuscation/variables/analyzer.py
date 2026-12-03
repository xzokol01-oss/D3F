"""Variable usage, dead local elimination, and safe deterministic renaming."""

from __future__ import annotations

import re
from typing import Any

from core.analysis.scope import ScopeAnalysisResult, VariableSymbol, analyze_scopes
from core.ast.nodes import (
    Block,
    Chunk,
    FunctionDeclStmt,
    FunctionExpr,
    IdentifierExpr,
    LocalName,
    LocalStmt,
    NodeTransformer,
    NodeVisitor,
    NumberLiteral,
    StringLiteral,
    TableConstructorExpr,
)
from core.lexer.tokens import KEYWORDS
from core.pipeline.pass_base import AnalysisPass, PassReport, PipelineContext
from deobfuscation.purity import is_side_effect_free, is_single_result_expr

_OBFUSCATED_NAME_RE = re.compile(r"^([Il1O0]{4,}|_0x[0-9a-fA-F]+|[a-zA-Z]_[0-9a-fA-F]{4,}|_{2,}[0-9]+)$")


class _DeadLocalEliminator(NodeTransformer):
    def __init__(self, scope: ScopeAnalysisResult) -> None:
        self.scope = scope
        self.removed_locals = 0

    def visit_LocalStmt(self, node: LocalStmt) -> LocalStmt | None:
        # Visit nested expressions/functions inside initializers first!
        node = self.generic_visit(node)
        # Remove only if ALL declared names in this LocalStmt are unused, immutable, non-upvalue,
        # and ALL initializer expressions are side-effect-free!
        if not node.names:
            return node
        for lname in node.names:
            vid = self.scope.decl_to_var.get(id(lname))
            sym = self.scope.variables.get(vid) if vid is not None else None
            if sym is None:
                return node
            if sym.reads > 0 or sym.writes > 0 or sym.is_upvalue:
                return node
        for val in node.values:
            if not is_side_effect_free(val, self.scope):
                return node

        self.removed_locals += len(node.names)
        return None


class _DeterministicRenamer(NodeVisitor):
    """Safely renames obfuscated local variable names without collisions or semantic changes."""

    def __init__(self, scope: ScopeAnalysisResult) -> None:
        self.scope = scope
        self.reserved: set[str] = set(KEYWORDS) | set(scope.global_reads.keys()) | set(scope.global_writes.keys())
        for sym in scope.variables.values():
            if not _OBFUSCATED_NAME_RE.match(sym.name):
                self.reserved.add(sym.name)
        self.counters: dict[str, int] = {}
        self.rename_map: dict[int, str] = {}

    def _alloc_name(self, sym: VariableSymbol) -> str:
        prefix = "var"
        if sym.kind == "param":
            prefix = "arg"
        elif sym.kind == "for_var":
            prefix = "idx"
        elif sym.kind == "local_func" or isinstance(sym.init_expr, FunctionExpr):
            prefix = "fn"
        elif isinstance(sym.init_expr, TableConstructorExpr):
            prefix = "tbl"
        elif isinstance(sym.init_expr, StringLiteral):
            prefix = "str"
        elif isinstance(sym.init_expr, NumberLiteral):
            prefix = "num"

        while True:
            n = self.counters.get(prefix, 0) + 1
            self.counters[prefix] = n
            cand = f"{prefix}_{n}"
            if cand not in self.reserved:
                self.reserved.add(cand)
                return cand

    def build_plan(self) -> dict[int, str]:
        for vid, sym in sorted(self.scope.variables.items()):
            if sym.kind == "implicit_self":
                continue
            if _OBFUSCATED_NAME_RE.match(sym.name):
                self.rename_map[vid] = self._alloc_name(sym)
        return self.rename_map

    def apply(self, chunk: Chunk) -> int:
        self.build_plan()
        if not self.rename_map:
            return 0
        self.visit(chunk)
        return len(self.rename_map)

    def visit_LocalName(self, node: LocalName) -> None:
        vid = self.scope.decl_to_var.get(id(node))
        if vid is not None and vid in self.rename_map:
            node.name = self.rename_map[vid]
        self.generic_visit(node)

    def visit_FunctionDeclStmt(self, node: FunctionDeclStmt) -> None:
        if node.is_local:
            vid = self.scope.decl_to_var.get(id(node))
            if vid is not None and vid in self.rename_map:
                node.name.parts[0] = self.rename_map[vid]
        self.generic_visit(node)

    def visit_IdentifierExpr(self, node: IdentifierExpr) -> None:
        vid = self.scope.expr_to_var.get(id(node))
        if vid is not None and vid in self.rename_map:
            node.name = self.rename_map[vid]


class VariableAnalysisPass(AnalysisPass):
    """Analyzes variable usage, removes dead pure locals, and optionally renames obfuscated locals."""

    name = "variable_analysis"
    depends_on = ("scope_analysis",)

    def run(self, ctx: PipelineContext, options: dict[str, Any]) -> PassReport:
        scope = analyze_scopes(ctx.chunk)
        ctx.scope = scope

        eliminator = _DeadLocalEliminator(scope)
        eliminator.visit(ctx.chunk)

        # Re-analyze if dead locals were pruned so unused chained locals or rename map stay exact
        if eliminator.removed_locals:
            scope = analyze_scopes(ctx.chunk)
            ctx.scope = scope

        renamed = 0
        do_rename = bool(options.get("rename_obfuscated_locals", ctx.settings.rename_obfuscated_locals)) and bool(
            options.get("_allow_rename", True)
        )
        if do_rename:
            renamer = _DeterministicRenamer(scope)
            renamed = renamer.apply(ctx.chunk)
            if renamed:
                ctx.scope = analyze_scopes(ctx.chunk)

        total_changes = eliminator.removed_locals + renamed
        changed: list[str] = []
        if eliminator.removed_locals:
            changed.append(f"Removed {eliminator.removed_locals} unused pure local variable(s)")
        if renamed:
            changed.append(f"Deterministically renamed {renamed} obfuscated local variable(s)")

        obf_count = sum(1 for s in scope.variables.values() if _OBFUSCATED_NAME_RE.match(s.name))
        detected: list[str] = [
            f"local_symbols ({len(scope.variables)})",
            f"functions ({len(scope.functions)})",
        ]
        if obf_count:
            detected.append(f"obfuscated_local_names ({obf_count})")
        if scope.env_accesses:
            detected.append(f"env_accesses ({', '.join(sorted(scope.env_accesses))})")

        return PassReport(
            pass_name=self.name,
            executed=True,
            detected=detected,
            changed=changed,
            change_count=total_changes,
            unresolved=[],
            verified=True,
        )
