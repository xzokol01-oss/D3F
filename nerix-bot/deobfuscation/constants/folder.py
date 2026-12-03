"""Safe static constant propagation and folding with exact Lua semantics."""

from __future__ import annotations

import math
from typing import Any

from core.analysis.scope import ScopeAnalysisResult, analyze_scopes
from core.ast.nodes import (
    BinaryExpr,
    BooleanLiteral,
    CallExpr,
    Expr,
    IdentifierExpr,
    MemberExpr,
    NilLiteral,
    NodeTransformer,
    NumberLiteral,
    ParenExpr,
    StringLiteral,
    UnaryExpr,
    clone_ast,
)
from core.pipeline.pass_base import AnalysisPass, PassReport, PipelineContext
from deobfuscation.purity import is_truthy_constant
from formatter.generator import format_lua_bytes


def _as_number(expr: Expr) -> int | float | None:
    if isinstance(expr, NumberLiteral):
        return expr.value
    return None


def _as_exact_int(expr: Expr) -> int | None:
    if isinstance(expr, NumberLiteral):
        v = expr.value
        if isinstance(v, int) and not isinstance(v, bool):
            return v
        if isinstance(v, float) and math.isfinite(v) and v.is_integer():
            return int(v)
    return None


def _to_u32(val: int) -> int:
    return val & 0xFFFFFFFF


def _to_u64(val: int) -> int:
    return val & 0xFFFFFFFFFFFFFFFF


def _lua_mod(a: int | float, b: int | float) -> int | float:
    # Lua floor modulo: a - floor(a / b) * b (matches Python for finite nonzero b)
    return a % b


def _lua_floor_div(a: int | float, b: int | float) -> int | float:
    return a // b


class _ConstantFolderTransformer(NodeTransformer):
    def __init__(self, scope: ScopeAnalysisResult) -> None:
        self.scope = scope
        self.propagated = 0
        self.folded_unary = 0
        self.folded_binary = 0
        self.folded_calls = 0

        # Precompute immutable local scalar constants
        self.const_vars: dict[int, Expr] = {}
        for vid, sym in scope.variables.items():
            if not sym.is_immutable or sym.init_expr is None:
                continue
            init = sym.init_expr
            if isinstance(init, (NilLiteral, BooleanLiteral, NumberLiteral)):
                self.const_vars[vid] = init
            elif isinstance(init, StringLiteral) and (len(init.raw_bytes) <= 64 or sym.reads <= 1):
                self.const_vars[vid] = init

    def visit_IdentifierExpr(self, node: IdentifierExpr) -> Expr:
        sym = self.scope.resolve_identifier(node)
        if sym is not None and sym.var_id in self.const_vars:
            replacement = clone_ast(self.const_vars[sym.var_id])
            replacement.span = node.span
            self.propagated += 1
            return replacement
        return node

    def visit_ParenExpr(self, node: ParenExpr) -> Expr:
        self.generic_visit(node)
        # If inner reduced to a literal, wrapping paren has no multi-return semantics left
        if isinstance(node.expr, (NilLiteral, BooleanLiteral, NumberLiteral, StringLiteral)):
            return node.expr
        return node

    def visit_UnaryExpr(self, node: UnaryExpr) -> Expr:
        self.generic_visit(node)
        op = node.op
        operand = node.operand

        if op == "not":
            truthy = is_truthy_constant(operand)
            if truthy is not None:
                self.folded_unary += 1
                return BooleanLiteral(value=not truthy, span=node.span)

        elif op == "-":
            num = _as_number(operand)
            if num is not None:
                self.folded_unary += 1
                return NumberLiteral(value=-num, span=node.span)

        elif op == "#":
            if isinstance(operand, StringLiteral):
                self.folded_unary += 1
                return NumberLiteral(value=len(operand.raw_bytes), span=node.span)

        elif op == "~":
            iv = _as_exact_int(operand)
            if iv is not None:
                self.folded_unary += 1
                # Signed 64-bit bitwise NOT matching Lua 5.3/5.4
                res = _to_u64(~iv)
                if res >= (1 << 63):
                    res -= 1 << 64
                return NumberLiteral(value=res, span=node.span)

        return node

    def visit_BinaryExpr(self, node: BinaryExpr) -> Expr:
        self.generic_visit(node)
        op = node.op
        left = node.left
        right = node.right

        # Numeric arithmetic
        ln = _as_number(left)
        rn = _as_number(right)
        if ln is not None and rn is not None and math.isfinite(ln) and math.isfinite(rn):
            res: int | float | None = None
            if op == "+":
                res = ln + rn
            elif op == "-":
                res = ln - rn
            elif op == "*":
                res = ln * rn
            elif op == "/":
                if rn != 0:
                    res = ln / rn
            elif op == "//":
                if rn != 0:
                    res = _lua_floor_div(ln, rn)
            elif op == "%":
                if rn != 0:
                    res = _lua_mod(ln, rn)
            elif op == "^":
                # Guard against huge exponents blowing up memory/time
                if abs(rn) <= 1024 and (abs(ln) <= 1_000_000 or abs(rn) <= 8):
                    try:
                        val = float(ln) ** float(rn)
                        if math.isfinite(val):
                            res = int(val) if (isinstance(ln, int) and isinstance(rn, int) and rn >= 0 and val.is_integer()) else val
                    except OverflowError:
                        res = None

            if res is not None:
                self.folded_binary += 1
                return NumberLiteral(value=res, span=node.span)

        # Bitwise binary operations (Lua 5.3+ 64-bit)
        li = _as_exact_int(left)
        ri = _as_exact_int(right)
        if li is not None and ri is not None and op in ("&", "|", "~", "<<", ">>"):
            if op == "&":
                u = _to_u64(li) & _to_u64(ri)
            elif op == "|":
                u = _to_u64(li) | _to_u64(ri)
            elif op == "~":
                u = _to_u64(li) ^ _to_u64(ri)
            elif op == "<<":
                u = 0 if (ri >= 64 or ri <= -64) else (_to_u64(li) << ri if ri >= 0 else _to_u64(li) >> (-ri))
                u = _to_u64(u)
            else:  # ">>" logical unsigned right shift in Lua 5.3+
                u = 0 if (ri >= 64 or ri <= -64) else (_to_u64(li) >> ri if ri >= 0 else _to_u64(li) << (-ri))
                u = _to_u64(u)
            signed = u - (1 << 64) if u >= (1 << 63) else u
            self.folded_binary += 1
            return NumberLiteral(value=signed, span=node.span)

        # String concatenation
        if op == "..":
            lb: bytes | None = None
            rb: bytes | None = None
            if isinstance(left, StringLiteral):
                lb = left.raw_bytes
            elif isinstance(left, NumberLiteral) and isinstance(left.value, int):
                lb = str(left.value).encode("ascii")
            if isinstance(right, StringLiteral):
                rb = right.raw_bytes
            elif isinstance(right, NumberLiteral) and isinstance(right.value, int):
                rb = str(right.value).encode("ascii")
            if lb is not None and rb is not None:
                joined = lb + rb
                self.folded_binary += 1
                return StringLiteral(raw_bytes=joined, raw_text=format_lua_bytes(joined), span=node.span)

        # Equality (==, ~=) between pure literals
        if op in ("==", "~=") and self._is_scalar_const(left) and self._is_scalar_const(right):
            eq_val = self._literal_equal(left, right)
            if eq_val is not None:
                self.folded_binary += 1
                return BooleanLiteral(value=(eq_val if op == "==" else not eq_val), span=node.span)

        # Ordering (<, <=, >, >=) between matching number or string literals
        if op in ("<", "<=", ">", ">="):
            if ln is not None and rn is not None and not (math.isnan(ln) or math.isnan(rn)):
                cmp_res = {
                    "<": ln < rn,
                    "<=": ln <= rn,
                    ">": ln > rn,
                    ">=": ln >= rn,
                }[op]
                self.folded_binary += 1
                return BooleanLiteral(value=cmp_res, span=node.span)
            if isinstance(left, StringLiteral) and isinstance(right, StringLiteral):
                cmp_res = {
                    "<": left.raw_bytes < right.raw_bytes,
                    "<=": left.raw_bytes <= right.raw_bytes,
                    ">": left.raw_bytes > right.raw_bytes,
                    ">=": left.raw_bytes >= right.raw_bytes,
                }[op]
                self.folded_binary += 1
                return BooleanLiteral(value=cmp_res, span=node.span)

        return node

    def visit_CallExpr(self, node: CallExpr) -> Expr:
        self.generic_visit(node)
        if not (isinstance(node.callee, MemberExpr) and isinstance(node.callee.base, IdentifierExpr)):
            return node
        mod = node.callee.base.name
        fn = node.callee.member
        if not self.scope.is_global_unshadowed(node.callee.base):
            return node

        # bit32.* 32-bit unsigned folding (common in Luau/Lua 5.2 obfuscators)
        if mod == "bit32" and node.args:
            ints = [_as_exact_int(a) for a in node.args]
            if all(v is not None for v in ints):
                vals = [v for v in ints if v is not None]
                res: int | None = None
                if fn == "bnot" and len(vals) == 1:
                    res = _to_u32(~_to_u32(vals[0]))
                elif fn == "band":
                    acc = 0xFFFFFFFF
                    for v in vals:
                        acc &= _to_u32(v)
                    res = acc
                elif fn == "bor":
                    acc = 0
                    for v in vals:
                        acc |= _to_u32(v)
                    res = acc
                elif fn == "bxor":
                    acc = 0
                    for v in vals:
                        acc ^= _to_u32(v)
                    res = acc
                elif fn == "lshift" and len(vals) == 2:
                    x, disp = _to_u32(vals[0]), vals[1]
                    res = 0 if abs(disp) >= 32 else (_to_u32(x << disp) if disp >= 0 else x >> (-disp))
                elif fn == "rshift" and len(vals) == 2:
                    x, disp = _to_u32(vals[0]), vals[1]
                    res = 0 if abs(disp) >= 32 else (x >> disp if disp >= 0 else _to_u32(x << (-disp)))
                elif fn == "arshift" and len(vals) == 2:
                    x, disp = _to_u32(vals[0]), vals[1]
                    signed_x = x - (1 << 32) if (x & 0x80000000) else x
                    if disp < 0:
                        res = 0 if disp <= -32 else _to_u32(x << (-disp))
                    elif disp >= 32:
                        res = 0xFFFFFFFF if signed_x < 0 else 0
                    else:
                        res = _to_u32(signed_x >> disp)
                elif fn == "extract" and len(vals) in (2, 3):
                    n_val = _to_u32(vals[0])
                    field = vals[1]
                    width = vals[2] if len(vals) == 3 else 1
                    if 0 <= field and width >= 1 and field + width <= 32:
                        res = (n_val >> field) & ((1 << width) - 1)
                if res is not None:
                    self.folded_calls += 1
                    return NumberLiteral(value=res, span=node.span)

        # Deterministic math.* folding
        if mod == "math" and node.args:
            nums = [_as_number(a) for a in node.args]
            if all(v is not None and math.isfinite(v) for v in nums):
                fvals = [v for v in nums if v is not None]
                mres: int | float | None = None
                if fn == "floor" and len(fvals) == 1:
                    mres = math.floor(fvals[0])
                elif fn == "ceil" and len(fvals) == 1:
                    mres = math.ceil(fvals[0])
                elif fn == "abs" and len(fvals) == 1:
                    mres = abs(fvals[0])
                elif fn == "min" and len(fvals) >= 1:
                    mres = min(fvals)
                elif fn == "max" and len(fvals) >= 1:
                    mres = max(fvals)
                elif fn == "fmod" and len(fvals) == 2 and fvals[1] != 0:
                    mres = math.fmod(fvals[0], fvals[1])
                if mres is not None:
                    self.folded_calls += 1
                    return NumberLiteral(value=mres, span=node.span)

        return node

    @staticmethod
    def _is_scalar_const(expr: Expr) -> bool:
        return isinstance(expr, (NilLiteral, BooleanLiteral, NumberLiteral, StringLiteral))

    @staticmethod
    def _literal_equal(a: Expr, b: Expr) -> bool | None:
        if isinstance(a, NilLiteral) and isinstance(b, NilLiteral):
            return True
        if isinstance(a, BooleanLiteral) and isinstance(b, BooleanLiteral):
            return a.value == b.value
        if isinstance(a, NumberLiteral) and isinstance(b, NumberLiteral):
            return a.value == b.value
        if isinstance(a, StringLiteral) and isinstance(b, StringLiteral):
            return a.raw_bytes == b.raw_bytes
        if type(a) is not type(b):
            return False
        return None


class ConstantFoldingPass(AnalysisPass):
    """Performs conservative constant propagation and exact Lua constant folding."""

    name = "constant_folding"
    depends_on = ("scope_analysis",)

    def run(self, ctx: PipelineContext, options: dict[str, Any]) -> PassReport:
        scope = analyze_scopes(ctx.chunk)
        ctx.scope = scope
        transformer = _ConstantFolderTransformer(scope)
        transformer.visit(ctx.chunk)

        total = (
            transformer.propagated
            + transformer.folded_unary
            + transformer.folded_binary
            + transformer.folded_calls
        )
        changed: list[str] = []
        if transformer.propagated:
            changed.append(f"Propagated {transformer.propagated} immutable scalar constant read(s)")
        if transformer.folded_unary:
            changed.append(f"Folded {transformer.folded_unary} constant unary expression(s)")
        if transformer.folded_binary:
            changed.append(f"Folded {transformer.folded_binary} constant binary expression(s)")
        if transformer.folded_calls:
            changed.append(f"Folded {transformer.folded_calls} constant bit32/math call(s)")

        detected = []
        if transformer.const_vars:
            detected.append(f"immutable_scalar_constants ({len(transformer.const_vars)})")

        return PassReport(
            pass_name=self.name,
            executed=True,
            detected=detected,
            changed=changed,
            change_count=total,
            unresolved=[],
            verified=True,
        )
