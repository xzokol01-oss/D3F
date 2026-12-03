"""Expression simplification passes."""

from __future__ import annotations

from typing import Any

from core.analysis.scope import ScopeAnalysisResult, analyze_scopes
from core.ast.nodes import (
    AssignStmt,
    BinaryExpr,
    BooleanLiteral,
    Chunk,
    CompoundAssignStmt,
    Expr,
    IdentifierExpr,
    IfExpr,
    IfExprClause,
    IndexExpr,
    MemberExpr,
    NodeTransformer,
    NodeVisitor,
    NumberLiteral,
    ParenExpr,
    StringLiteral,
    TableConstructorExpr,
    UnaryExpr,
    clone_ast,
)
from core.pipeline.pass_base import AnalysisPass, PassReport, PipelineContext
from deobfuscation.purity import is_side_effect_free, is_single_result_expr, is_truthy_constant


def _extract_table_const_map(
    tbl: TableConstructorExpr,
    scope: ScopeAnalysisResult,
) -> dict[tuple[str, Any], Expr] | None:
    """Build static key->value map for pure literal-only TableConstructorExpr, or None if unsafe."""
    if not tbl.fields:
        return {}
    entries: dict[tuple[str, Any], Expr] = {}
    array_idx = 1
    explicit_num_keys: set[int | float] = set()

    for fld in tbl.fields:
        if not is_side_effect_free(fld.value, scope):
            return None
        if fld.key is None:
            if not is_single_result_expr(fld.value):
                return None
            key_tuple = ("num", array_idx)
            array_idx += 1
            entries[key_tuple] = fld.value
        else:
            if not is_side_effect_free(fld.key, scope):
                return None
            if isinstance(fld.key, StringLiteral):
                entries[("str", fld.key.raw_bytes)] = fld.value
            elif isinstance(fld.key, BooleanLiteral):
                entries[("bool", fld.key.value)] = fld.value
            elif isinstance(fld.key, NumberLiteral):
                num = fld.key.value
                norm = int(num) if (isinstance(num, float) and num.is_integer()) else num
                explicit_num_keys.add(norm)
                entries[("num", norm)] = fld.value
            else:
                return None

    # Abort if explicit numeric key overlaps implicit array slots 1..array_idx-1
    for i in range(1, array_idx):
        if i in explicit_num_keys:
            return None

    return entries


def _lookup_key_tuple(expr: Expr | str) -> tuple[str, Any] | None:
    if isinstance(expr, str):
        return ("str", expr.encode("utf-8"))
    if isinstance(expr, StringLiteral):
        return ("str", expr.raw_bytes)
    if isinstance(expr, BooleanLiteral):
        return ("bool", expr.value)
    if isinstance(expr, NumberLiteral):
        num = expr.value
        norm = int(num) if (isinstance(num, float) and num.is_integer()) else num
        return ("num", norm)
    return None


class _SafeConstTableFinder(NodeVisitor):
    """Finds immutable local tables whose ONLY references are static constant reads."""

    def __init__(self, scope: ScopeAnalysisResult) -> None:
        self.scope = scope
        self.candidates: dict[int, dict[tuple[str, Any], Expr]] = {}
        self._disqualified: set[int] = set()

        for vid, sym in scope.variables.items():
            if sym.kind == "local" and sym.is_immutable and isinstance(sym.init_expr, TableConstructorExpr):
                tmap = _extract_table_const_map(sym.init_expr, scope)
                if tmap is not None:
                    # Only propagate scalar-valued slots cleanly
                    if all(
                        isinstance(v, (BooleanLiteral, NumberLiteral, StringLiteral))
                        for v in tmap.values()
                    ):
                        self.candidates[vid] = tmap

    def _check_base_or_disqualify(self, expr: Expr) -> None:
        if isinstance(expr, IdentifierExpr):
            sym = self.scope.resolve_identifier(expr)
            if sym is not None:
                self._disqualified.add(sym.var_id)

    def visit_AssignStmt(self, node: AssignStmt) -> None:
        for val in node.values:
            self.visit(val)
        for tgt in node.targets:
            if isinstance(tgt, IndexExpr) and isinstance(tgt.base, IdentifierExpr):
                sym = self.scope.resolve_identifier(tgt.base)
                if sym is not None:
                    self._disqualified.add(sym.var_id)
            elif isinstance(tgt, MemberExpr) and isinstance(tgt.base, IdentifierExpr):
                sym = self.scope.resolve_identifier(tgt.base)
                if sym is not None:
                    self._disqualified.add(sym.var_id)
            self.visit(tgt)

    def visit_CompoundAssignStmt(self, node: CompoundAssignStmt) -> None:
        self.visit(node.value)
        if isinstance(node.target, (IndexExpr, MemberExpr)) and isinstance(node.target.base, IdentifierExpr):
            sym = self.scope.resolve_identifier(node.target.base)
            if sym is not None:
                self._disqualified.add(sym.var_id)
        self.visit(node.target)

    def visit_IndexExpr(self, node: IndexExpr) -> None:
        if isinstance(node.base, IdentifierExpr):
            sym = self.scope.resolve_identifier(node.base)
            if sym is not None and sym.var_id in self.candidates:
                if _lookup_key_tuple(node.index) is None:
                    self._disqualified.add(sym.var_id)
                self.visit(node.index)
                return
        self.generic_visit(node)

    def visit_MemberExpr(self, node: MemberExpr) -> None:
        if isinstance(node.base, IdentifierExpr):
            sym = self.scope.resolve_identifier(node.base)
            if sym is not None and sym.var_id in self.candidates:
                return
        self.generic_visit(node)

    def visit_IdentifierExpr(self, node: IdentifierExpr) -> None:
        # Any bare reference (not directly inside a static IndexExpr/MemberExpr) disqualifies the table
        sym = self.scope.resolve_identifier(node)
        if sym is not None and sym.var_id in self.candidates:
            self._disqualified.add(sym.var_id)

    def safe_tables(self) -> dict[int, dict[tuple[str, Any], Expr]]:
        return {vid: tmap for vid, tmap in self.candidates.items() if vid not in self._disqualified}


class _ExpressionSimplifierTransformer(NodeTransformer):
    def __init__(self, scope: ScopeAnalysisResult, safe_tables: dict[int, dict[tuple[str, Any], Expr]]) -> None:
        self.scope = scope
        self.safe_tables = safe_tables
        self.simplifications = 0

    @staticmethod
    def _wrap_if_multiret(expr: Expr) -> Expr:
        if is_single_result_expr(expr):
            return expr
        return ParenExpr(expr=expr, span=expr.span)

    def visit_UnaryExpr(self, node: UnaryExpr) -> Expr:
        self.generic_visit(node)
        if node.op == "not" and isinstance(node.operand, BinaryExpr):
            if node.operand.op == "==":
                self.simplifications += 1
                return BinaryExpr(op="~=", left=node.operand.left, right=node.operand.right, span=node.span)
            if node.operand.op == "~=":
                self.simplifications += 1
                return BinaryExpr(op="==", left=node.operand.left, right=node.operand.right, span=node.span)
        return node

    def visit_BinaryExpr(self, node: BinaryExpr) -> Expr:
        self.generic_visit(node)
        if node.op == "and":
            truthy = is_truthy_constant(node.left)
            if truthy is False:
                self.simplifications += 1
                return node.left
            if truthy is True:
                self.simplifications += 1
                return self._wrap_if_multiret(node.right)
        elif node.op == "or":
            truthy = is_truthy_constant(node.left)
            if truthy is True:
                self.simplifications += 1
                return node.left
            if truthy is False:
                self.simplifications += 1
                return self._wrap_if_multiret(node.right)
        return node

    def visit_IfExpr(self, node: IfExpr) -> Expr:
        self.generic_visit(node)
        remaining: list[IfExprClause] = []
        for clause in node.clauses:
            truthy = is_truthy_constant(clause.condition)
            if truthy is True:
                self.simplifications += 1
                if not remaining:
                    return self._wrap_if_multiret(clause.expr)
                return IfExpr(clauses=remaining, else_expr=clause.expr, span=node.span)
            if truthy is False:
                self.simplifications += 1
                continue
            remaining.append(clause)
        if not remaining:
            self.simplifications += 1
            return self._wrap_if_multiret(node.else_expr)
        node.clauses = remaining
        return node

    def _resolve_table_read(self, base: Expr, key: Expr | str) -> Expr | None:
        key_t = _lookup_key_tuple(key)
        if key_t is None:
            return None
        unwrapped = base
        while isinstance(unwrapped, ParenExpr):
            unwrapped = unwrapped.expr
        if isinstance(unwrapped, TableConstructorExpr):
            tmap = _extract_table_const_map(unwrapped, self.scope)
            if tmap is not None and key_t in tmap:
                val = clone_ast(tmap[key_t])
                return val
        elif isinstance(unwrapped, IdentifierExpr):
            sym = self.scope.resolve_identifier(unwrapped)
            if sym is not None and sym.var_id in self.safe_tables:
                tmap = self.safe_tables[sym.var_id]
                if key_t in tmap:
                    return clone_ast(tmap[key_t])
        return None

    def visit_IndexExpr(self, node: IndexExpr) -> Expr:
        self.generic_visit(node)
        resolved = self._resolve_table_read(node.base, node.index)
        if resolved is not None:
            resolved.span = node.span
            self.simplifications += 1
            return resolved
        return node

    def visit_MemberExpr(self, node: MemberExpr) -> Expr:
        self.generic_visit(node)
        resolved = self._resolve_table_read(node.base, node.member)
        if resolved is not None:
            resolved.span = node.span
            self.simplifications += 1
            return resolved
        return node


class ExpressionSimplificationPass(AnalysisPass):
    """Simplifies boolean short-circuits, Luau if-expressions, and pure constant table reads."""

    name = "expression_simplification"
    depends_on = ("scope_analysis",)

    def run(self, ctx: PipelineContext, options: dict[str, Any]) -> PassReport:
        scope = analyze_scopes(ctx.chunk)
        ctx.scope = scope
        finder = _SafeConstTableFinder(scope)
        finder.visit(ctx.chunk)
        safe_tables = finder.safe_tables()

        transformer = _ExpressionSimplifierTransformer(scope, safe_tables)
        transformer.visit(ctx.chunk)

        detected: list[str] = []
        if safe_tables:
            detected.append(f"immutable_const_tables ({len(safe_tables)})")

        changed: list[str] = []
        if transformer.simplifications:
            changed.append(f"Simplified {transformer.simplifications} expression(s) / table constant lookup(s)")

        return PassReport(
            pass_name=self.name,
            executed=True,
            detected=detected,
            changed=changed,
            change_count=transformer.simplifications,
            unresolved=[],
            verified=True,
        )
