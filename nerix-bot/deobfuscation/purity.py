"""Shared purity and expression classification helpers."""

from __future__ import annotations

from core.analysis.scope import ScopeAnalysisResult
from core.ast.nodes import (
    BooleanLiteral,
    CallExpr,
    Expr,
    FunctionExpr,
    IdentifierExpr,
    MethodCallExpr,
    NilLiteral,
    NumberLiteral,
    ParenExpr,
    StringLiteral,
    TableConstructorExpr,
    UnaryExpr,
    VarargExpr,
)


def is_single_result_expr(expr: Expr) -> bool:
    """Return True if expr always produces at most 1 value in Lua."""
    return not isinstance(expr, (CallExpr, MethodCallExpr, VarargExpr))


def is_literal_expr(expr: Expr) -> bool:
    """Return True if expr is a primitive scalar literal."""
    return isinstance(expr, (NilLiteral, BooleanLiteral, NumberLiteral, StringLiteral))


def is_truthy_constant(expr: Expr) -> bool | None:
    """Return True/False if truthiness is statically known, else None."""
    if isinstance(expr, (NilLiteral,)):
        return False
    if isinstance(expr, BooleanLiteral):
        return expr.value
    if isinstance(expr, (NumberLiteral, StringLiteral, FunctionExpr)):
        return True
    if isinstance(expr, TableConstructorExpr) and is_side_effect_free(expr, scope=None):
        return True
    return None


def is_side_effect_free(expr: Expr, scope: ScopeAnalysisResult | None) -> bool:
    """Conservatively check whether evaluating expr can have zero side effects."""
    if isinstance(expr, (NilLiteral, BooleanLiteral, NumberLiteral, StringLiteral, FunctionExpr, VarargExpr)):
        return True
    if isinstance(expr, IdentifierExpr):
        # Locals have no metamethod hooks on read; globals might hit _ENV.__index
        return scope is not None and scope.resolve_identifier(expr) is not None
    if isinstance(expr, ParenExpr):
        return is_side_effect_free(expr.expr, scope)
    if isinstance(expr, UnaryExpr) and expr.op == "not":
        return is_side_effect_free(expr.operand, scope)
    if isinstance(expr, TableConstructorExpr):
        return all(
            (f.key is None or is_side_effect_free(f.key, scope))
            and is_side_effect_free(f.value, scope)
            for f in expr.fields
        )
    return False
