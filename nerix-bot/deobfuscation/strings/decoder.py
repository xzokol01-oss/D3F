"""Safe static string literal normalization and library string reconstruction."""

from __future__ import annotations

import re
from typing import Any

from core.analysis.scope import ScopeAnalysisResult, analyze_scopes
from core.ast.nodes import (
    CallExpr,
    Chunk,
    Expr,
    IdentifierExpr,
    MemberExpr,
    NodeTransformer,
    NumberLiteral,
    StringLiteral,
    TableConstructorExpr,
)
from core.pipeline.pass_base import AnalysisPass, PassReport, PipelineContext
from formatter.generator import format_lua_bytes

_ESCAPE_SEQ_RE = re.compile(r"\\(\d{1,3}|x[0-9a-fA-F]{2}|u\{[0-9a-fA-F]+\})")


class _StringRecoveryTransformer(NodeTransformer):
    def __init__(self, scope: ScopeAnalysisResult) -> None:
        self.scope = scope
        self.normalized_escapes = 0
        self.folded_string_calls = 0
        self.folded_table_concats = 0
        self.detected: list[str] = []

    def _is_unshadowed_member(self, expr: Expr, mod: str, member: str) -> bool:
        return (
            isinstance(expr, MemberExpr)
            and expr.member == member
            and isinstance(expr.base, IdentifierExpr)
            and expr.base.name == mod
            and self.scope.is_global_unshadowed(expr.base)
        )

    @staticmethod
    def _is_int_in_range(expr: Expr, lo: int, hi: int) -> int | None:
        if isinstance(expr, NumberLiteral):
            v = expr.value
            if isinstance(v, int) and not isinstance(v, bool) and lo <= v <= hi:
                return v
            if isinstance(v, float) and v.is_integer() and lo <= int(v) <= hi:
                return int(v)
        return None

    def visit_StringLiteral(self, node: StringLiteral) -> StringLiteral:
        if node.raw_text and _ESCAPE_SEQ_RE.search(node.raw_text):
            # Check whether decoded bytes represent clean printable UTF-8 text
            try:
                text = node.raw_bytes.decode("utf-8")
            except UnicodeDecodeError:
                text = None
            if text is not None and any(32 <= ord(ch) < 127 for ch in text):
                cleaned = format_lua_bytes(node.raw_bytes, quote='"', prefer_long=False)
                if cleaned != node.raw_text:
                    self.normalized_escapes += 1
                    return StringLiteral(
                        raw_bytes=node.raw_bytes,
                        raw_text=cleaned,
                        quote_style="short",
                        span=node.span,
                    )
        return node

    def visit_CallExpr(self, node: CallExpr) -> Expr:
        self.generic_visit(node)

        # string.char(b1, b2, ...)
        if self._is_unshadowed_member(node.callee, "string", "char") and node.args:
            byte_vals: list[int] = []
            ok = True
            for arg in node.args:
                val = self._is_int_in_range(arg, 0, 255)
                if val is None:
                    ok = False
                    break
                byte_vals.append(val)
            if ok:
                raw = bytes(byte_vals)
                self.folded_string_calls += 1
                self.detected.append("static string.char(...) call")
                return StringLiteral(
                    raw_bytes=raw,
                    raw_text=format_lua_bytes(raw),
                    span=node.span,
                )

        # string.reverse("...")
        if self._is_unshadowed_member(node.callee, "string", "reverse") and len(node.args) == 1:
            if isinstance(node.args[0], StringLiteral):
                rev = node.args[0].raw_bytes[::-1]
                self.folded_string_calls += 1
                self.detected.append("static string.reverse(...) call")
                return StringLiteral(raw_bytes=rev, raw_text=format_lua_bytes(rev), span=node.span)

        # string.len("...")
        if self._is_unshadowed_member(node.callee, "string", "len") and len(node.args) == 1:
            if isinstance(node.args[0], StringLiteral):
                self.folded_string_calls += 1
                self.detected.append("static string.len(...) call")
                return NumberLiteral(value=len(node.args[0].raw_bytes), span=node.span)

        # string.byte("...", [i]) — only 1-result form without j
        if self._is_unshadowed_member(node.callee, "string", "byte") and 1 <= len(node.args) <= 2:
            if isinstance(node.args[0], StringLiteral):
                data = node.args[0].raw_bytes
                idx = 1
                if len(node.args) == 2:
                    parsed_idx = self._is_int_in_range(node.args[1], 1, max(1, len(data)))
                    if parsed_idx is None:
                        return node
                    idx = parsed_idx
                if 1 <= idx <= len(data):
                    self.folded_string_calls += 1
                    self.detected.append("static string.byte(...) call")
                    return NumberLiteral(value=data[idx - 1], span=node.span)

        # table.concat({"a", "b"}, [sep, [i, [j]]])
        if self._is_unshadowed_member(node.callee, "table", "concat") and 1 <= len(node.args) <= 4:
            tbl = node.args[0]
            if isinstance(tbl, TableConstructorExpr) and all(f.key is None for f in tbl.fields):
                sep = b""
                if len(node.args) >= 2:
                    if not isinstance(node.args[1], StringLiteral):
                        return node
                    sep = node.args[1].raw_bytes
                i_bound = 1
                j_bound = len(tbl.fields)
                if len(node.args) >= 3:
                    iv = self._is_int_in_range(node.args[2], 1, max(1, len(tbl.fields) + 1))
                    if iv is None:
                        return node
                    i_bound = iv
                if len(node.args) == 4:
                    jv = self._is_int_in_range(node.args[3], 0, len(tbl.fields))
                    if jv is None:
                        return node
                    j_bound = jv

                pieces: list[bytes] = []
                valid = True
                for fld in tbl.fields[i_bound - 1 : j_bound] if i_bound <= j_bound else []:
                    val = fld.value
                    if isinstance(val, StringLiteral):
                        pieces.append(val.raw_bytes)
                    elif isinstance(val, NumberLiteral) and isinstance(val.value, int):
                        pieces.append(str(val.value).encode("ascii"))
                    else:
                        valid = False
                        break
                if valid:
                    joined = sep.join(pieces)
                    self.folded_table_concats += 1
                    self.detected.append("static table.concat(...) call")
                    return StringLiteral(raw_bytes=joined, raw_text=format_lua_bytes(joined), span=node.span)

        return node


class StringRecoveryPass(AnalysisPass):
    """Recovers encoded string literals and folds pure string/table.concat expressions."""

    name = "string_recovery"
    depends_on = ("scope_analysis",)

    def run(self, ctx: PipelineContext, options: dict[str, Any]) -> PassReport:
        scope = analyze_scopes(ctx.chunk)
        ctx.scope = scope
        transformer = _StringRecoveryTransformer(scope)
        transformer.visit(ctx.chunk)

        total = (
            transformer.normalized_escapes
            + transformer.folded_string_calls
            + transformer.folded_table_concats
        )
        changed: list[str] = []
        if transformer.normalized_escapes:
            changed.append(f"Normalized {transformer.normalized_escapes} escaped string literal(s)")
        if transformer.folded_string_calls:
            changed.append(f"Folded {transformer.folded_string_calls} static string.* call(s)")
        if transformer.folded_table_concats:
            changed.append(f"Folded {transformer.folded_table_concats} static table.concat(...) call(s)")

        detected = sorted(set(transformer.detected))
        if transformer.normalized_escapes:
            detected.append(f"escaped_string_literals ({transformer.normalized_escapes})")

        return PassReport(
            pass_name=self.name,
            executed=True,
            detected=detected,
            changed=changed,
            change_count=total,
            unresolved=[],
            verified=True,
        )
