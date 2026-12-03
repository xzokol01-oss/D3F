"""Deterministic, precedence-aware Lua/Luau AST source generator."""

from __future__ import annotations

import re

from config.settings import EngineSettings
from core.ast.nodes import (
    AssignStmt,
    BinaryExpr,
    Block,
    BooleanLiteral,
    BreakStmt,
    CallExpr,
    CallStmt,
    Chunk,
    CompoundAssignStmt,
    ContinueStmt,
    DoStmt,
    EmptyStmt,
    Expr,
    FunctionBody,
    FunctionDeclStmt,
    FunctionExpr,
    GenericForStmt,
    GotoStmt,
    IdentifierExpr,
    IfExpr,
    IfStmt,
    IndexExpr,
    InterpStringExpr,
    LabelStmt,
    LocalName,
    LocalStmt,
    MemberExpr,
    MethodCallExpr,
    NilLiteral,
    NumberLiteral,
    NumericForStmt,
    ParenExpr,
    RawTypeNode,
    RepeatStmt,
    ReturnStmt,
    Statement,
    StringLiteral,
    TableConstructorExpr,
    TableField,
    TypeAliasStmt,
    TypeCastExpr,
    TypeNode,
    UnaryExpr,
    VarargExpr,
    WhileStmt,
)
from core.lexer.tokens import KEYWORDS

_IDENT_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")

_BIN_PREC: dict[str, tuple[int, bool]] = {
    # op -> (prec, is_right_assoc)
    "or": (1, False),
    "and": (2, False),
    "<": (3, False),
    ">": (3, False),
    "<=": (3, False),
    ">=": (3, False),
    "~=": (3, False),
    "==": (3, False),
    "|": (4, False),
    "~": (5, False),
    "&": (6, False),
    "<<": (7, False),
    ">>": (7, False),
    "..": (8, True),
    "+": (9, False),
    "-": (9, False),
    "*": (10, False),
    "/": (10, False),
    "//": (10, False),
    "%": (10, False),
    "^": (12, True),
}

_UNARY_PREC = 11
_CAST_PREC = 13
_PRIMARY_PREC = 14


def _is_valid_lua_ident(name: str) -> bool:
    return bool(_IDENT_RE.match(name)) and name not in KEYWORDS


def format_lua_bytes(
    raw_bytes: bytes,
    *,
    quote: str = '"',
    prefer_long: bool = False,
    allow_interp_escapes: bool = False,
) -> str:
    """Format arbitrary Lua byte string safely into valid Lua/Luau literal syntax."""
    if prefer_long:
        try:
            text = raw_bytes.decode("utf-8")
        except UnicodeDecodeError:
            text = ""
        if text and "\r" not in text and all((ch >= " " or ch in ("\n", "\t")) and ord(ch) != 0x7F for ch in text):
            level = 0
            while True:
                closing = "]" + ("=" * level) + "]"
                if closing not in text and not text.endswith("]" + ("=" * level)):
                    break
                level += 1
            eq = "=" * level
            prefix_nl = "\n" if text.startswith("\n") else ""
            return f"[{eq}[{prefix_nl}{text}]{eq}]"

    # Attempt clean UTF-8 encoding first; fall back to raw byte escaping for binary blobs
    simple_escapes = {
        0x07: "\\a",
        0x08: "\\b",
        0x0C: "\\f",
        0x0A: "\\n",
        0x0D: "\\r",
        0x09: "\\t",
        0x0B: "\\v",
        0x5C: "\\\\",
    }
    if quote == '"':
        simple_escapes[0x22] = '\\"'
    elif quote == "'":
        simple_escapes[0x27] = "\\'"
    elif quote == "`":
        simple_escapes[0x60] = "\\`"

    out: list[str] = []
    try:
        decoded = raw_bytes.decode("utf-8")
        # Check that decoded text does not contain disallowed control chars that might corrupt formatting
        for ch in decoded:
            cp = ord(ch)
            if cp in simple_escapes:
                out.append(simple_escapes[cp])
            elif allow_interp_escapes and ch in ("{", "}"):
                out.append("\\" + ch)
            elif cp < 0x20 or cp == 0x7F:
                out.append(f"\\{cp:03d}")
            else:
                out.append(ch)
        return f"{quote}{''.join(out)}{quote}" if quote else "".join(out)
    except UnicodeDecodeError:
        for b in raw_bytes:
            if b in simple_escapes:
                out.append(simple_escapes[b])
            elif allow_interp_escapes and b in (ord("{"), ord("}")):
                out.append("\\" + chr(b))
            elif 0x20 <= b <= 0x7E:
                out.append(chr(b))
            else:
                out.append(f"\\{b:03d}")
        return f"{quote}{''.join(out)}{quote}" if quote else "".join(out)


class SourceGenerator:
    """Renders AST nodes into readable, syntactically valid Lua/Luau source code."""

    def __init__(self, settings: EngineSettings | None = None) -> None:
        self.settings = settings or EngineSettings()
        self.indent_unit = self.settings.indent_unit()

    def generate(self, chunk: Chunk) -> str:
        lines = self._emit_block_lines(chunk.body, indent=0)
        if not lines:
            return ""
        return "\n".join(lines) + "\n"

    def _pad(self, indent: int) -> str:
        return self.indent_unit * indent

    @staticmethod
    def _stmt_starts_with_paren(stmt: Statement) -> bool:
        def base_starts_paren(expr: Expr) -> bool:
            cur: Expr = expr
            while isinstance(cur, (IndexExpr, MemberExpr, CallExpr, MethodCallExpr)):
                if isinstance(cur, (IndexExpr, MemberExpr)):
                    cur = cur.base
                elif isinstance(cur, CallExpr):
                    cur = cur.callee
                else:
                    cur = cur.receiver
            return isinstance(cur, ParenExpr) or not isinstance(cur, IdentifierExpr)

        if isinstance(stmt, CallStmt):
            return base_starts_paren(stmt.call)
        if isinstance(stmt, AssignStmt) and stmt.targets:
            return base_starts_paren(stmt.targets[0])
        if isinstance(stmt, CompoundAssignStmt):
            return base_starts_paren(stmt.target)
        return False

    def _emit_block_lines(self, block: Block, indent: int) -> list[str]:
        non_empty_stmts = [s for s in block.statements if not isinstance(s, EmptyStmt)]
        rendered_blocks: list[tuple[Statement, list[str]]] = [
            (stmt, self._emit_statement(stmt, indent)) for stmt in non_empty_stmts
        ]
        lines: list[str] = []
        for idx, (stmt, stmt_lines) in enumerate(rendered_blocks):
            if (
                idx + 1 < len(rendered_blocks)
                and rendered_blocks[idx + 1][1]
                and rendered_blocks[idx + 1][1][0].lstrip().startswith("(")
                and stmt_lines
                and not isinstance(
                    stmt,
                    (DoStmt, WhileStmt, RepeatStmt, IfStmt, FunctionDeclStmt, NumericForStmt, GenericForStmt),
                )
            ):
                stmt_lines[-1] = stmt_lines[-1] + ";"
            lines.extend(stmt_lines)
        return lines

    def _emit_statement(self, stmt: Statement, indent: int) -> list[str]:
        p = self._pad(indent)

        if isinstance(stmt, EmptyStmt):
            return []

        if isinstance(stmt, DoStmt):
            lines = [f"{p}do"]
            lines.extend(self._emit_block_lines(stmt.body, indent + 1))
            lines.append(f"{p}end")
            return lines

        if isinstance(stmt, AssignStmt):
            lhs = ", ".join(self._emit_expr(t) for t in stmt.targets)
            rhs = self._emit_expr_list(stmt.values, multi_tail=True)
            return [f"{p}{lhs} = {rhs}"]

        if isinstance(stmt, CompoundAssignStmt):
            return [f"{p}{self._emit_expr(stmt.target)} {stmt.op} {self._emit_expr(stmt.value)}"]

        if isinstance(stmt, LocalStmt):
            names = ", ".join(self._emit_local_name(n) for n in stmt.names)
            if stmt.values:
                vals = self._emit_expr_list(stmt.values, multi_tail=True)
                return [f"{p}local {names} = {vals}"]
            return [f"{p}local {names}"]

        if isinstance(stmt, FunctionDeclStmt):
            attrs = [f"{p}{attr}" for attr in stmt.attributes]
            prefix = "local function " if stmt.is_local else "function "
            fname = ".".join(stmt.name.parts)
            if stmt.name.method:
                fname = f"{fname}:{stmt.name.method}"
            sig, body_lines, end_line = self._emit_function_parts(stmt.body, indent)
            return [*attrs, f"{p}{prefix}{fname}{sig}", *body_lines, end_line]

        if isinstance(stmt, CallStmt):
            return [f"{p}{self._emit_expr(stmt.call)}"]

        if isinstance(stmt, IfStmt):
            lines: list[str] = []
            for idx, clause in enumerate(stmt.clauses):
                kw = "if" if idx == 0 else "elseif"
                lines.append(f"{p}{kw} {self._emit_expr(clause.condition)} then")
                lines.extend(self._emit_block_lines(clause.body, indent + 1))
            if stmt.else_body is not None:
                lines.append(f"{p}else")
                lines.extend(self._emit_block_lines(stmt.else_body, indent + 1))
            lines.append(f"{p}end")
            return lines

        if isinstance(stmt, WhileStmt):
            lines = [f"{p}while {self._emit_expr(stmt.condition)} do"]
            lines.extend(self._emit_block_lines(stmt.body, indent + 1))
            lines.append(f"{p}end")
            return lines

        if isinstance(stmt, RepeatStmt):
            lines = [f"{p}repeat"]
            lines.extend(self._emit_block_lines(stmt.body, indent + 1))
            lines.append(f"{p}until {self._emit_expr(stmt.condition)}")
            return lines

        if isinstance(stmt, NumericForStmt):
            var_s = self._emit_local_name(stmt.var)
            bounds = f"{self._emit_expr(stmt.start)}, {self._emit_expr(stmt.stop)}"
            if stmt.step is not None:
                bounds += f", {self._emit_expr(stmt.step)}"
            lines = [f"{p}for {var_s} = {bounds} do"]
            lines.extend(self._emit_block_lines(stmt.body, indent + 1))
            lines.append(f"{p}end")
            return lines

        if isinstance(stmt, GenericForStmt):
            vars_s = ", ".join(self._emit_local_name(v) for v in stmt.vars)
            iters_s = self._emit_expr_list(stmt.iterators, multi_tail=True)
            lines = [f"{p}for {vars_s} in {iters_s} do"]
            lines.extend(self._emit_block_lines(stmt.body, indent + 1))
            lines.append(f"{p}end")
            return lines

        if isinstance(stmt, ReturnStmt):
            if not stmt.values:
                return [f"{p}return"]
            return [f"{p}return {self._emit_expr_list(stmt.values, multi_tail=True)}"]

        if isinstance(stmt, BreakStmt):
            return [f"{p}break"]

        if isinstance(stmt, ContinueStmt):
            return [f"{p}continue"]

        if isinstance(stmt, GotoStmt):
            return [f"{p}goto {stmt.label}"]

        if isinstance(stmt, LabelStmt):
            return [f"{p}::{stmt.name}::"]

        if isinstance(stmt, TypeAliasStmt):
            exp = "export " if stmt.exported else ""
            gens = f"<{', '.join(stmt.generics)}>" if stmt.generics else ""
            return [f"{p}{exp}type {stmt.name}{gens} = {self._emit_type(stmt.type_value)}"]

        raise TypeError(f"Unsupported statement AST node: {type(stmt).__name__}")

    def _emit_local_name(self, name: LocalName) -> str:
        if name.type_annotation is not None:
            return f"{name.name}: {self._emit_type(name.type_annotation)}"
        return name.name

    @staticmethod
    def _emit_type(type_node: TypeNode) -> str:
        if isinstance(type_node, RawTypeNode):
            return type_node.text
        raise TypeError(f"Unsupported type AST node: {type(type_node).__name__}")

    def _emit_function_parts(self, body: FunctionBody, indent: int) -> tuple[str, list[str], str]:
        p = self._pad(indent)
        gens = f"<{', '.join(body.generics)}>" if body.generics else ""
        param_parts = [self._emit_local_name(param) for param in body.params]
        if body.has_vararg:
            if body.vararg_type is not None:
                param_parts.append(f"...: {self._emit_type(body.vararg_type)}")
            else:
                param_parts.append("...")
        ret = f": {self._emit_type(body.return_type)}" if body.return_type is not None else ""
        sig = f"{gens}({', '.join(param_parts)}){ret}"
        body_lines = self._emit_block_lines(body.body, indent + 1)
        return sig, body_lines, f"{p}end"

    def _emit_expr_list(self, exprs: list[Expr], *, multi_tail: bool = False) -> str:
        rendered: list[str] = []
        last_idx = len(exprs) - 1
        for i, e in enumerate(exprs):
            preserve_tail_paren = multi_tail and (i == last_idx)
            rendered.append(self._emit_expr(e, preserve_multiret_paren=preserve_tail_paren))
        return ", ".join(rendered)

    @classmethod
    def _expr_precedence(cls, expr: Expr) -> int:
        while isinstance(expr, ParenExpr):
            expr = expr.expr
        if isinstance(expr, BinaryExpr):
            return _BIN_PREC[expr.op][0]
        if isinstance(expr, UnaryExpr):
            return _UNARY_PREC
        if isinstance(expr, TypeCastExpr):
            return _CAST_PREC
        if isinstance(expr, IfExpr):
            return 0
        return _PRIMARY_PREC

    @classmethod
    def _is_prefix_expr(cls, expr: Expr) -> bool:
        while isinstance(expr, ParenExpr):
            expr = expr.expr
        return isinstance(
            expr,
            (IdentifierExpr, IndexExpr, MemberExpr, CallExpr, MethodCallExpr),
        )

    def _emit_prefix_base(self, expr: Expr) -> str:
        rendered = self._emit_expr(expr)
        if self._is_prefix_expr(expr):
            return rendered
        return f"({rendered})"

    def _emit_expr(self, expr: Expr, *, preserve_multiret_paren: bool = False) -> str:
        if isinstance(expr, NilLiteral):
            return "nil"

        if isinstance(expr, BooleanLiteral):
            return "true" if expr.value else "false"

        if isinstance(expr, NumberLiteral):
            if isinstance(expr.value, int):
                return str(expr.value)
            # Clean float rendering matching Lua
            if expr.value != expr.value:
                return "0 / 0"
            if expr.value == float("inf"):
                return "1 / 0"
            if expr.value == float("-inf"):
                return "-1 / 0"
            if expr.value.is_integer():
                return repr(expr.value)
            return repr(expr.value)

        if isinstance(expr, StringLiteral):
            prefer_long = expr.quote_style == "long"
            return format_lua_bytes(expr.raw_bytes, quote='"', prefer_long=prefer_long)

        if isinstance(expr, InterpStringExpr):
            buf = ["`"]
            for i, part in enumerate(expr.parts):
                buf.append(format_lua_bytes(part, quote="", allow_interp_escapes=True))
                if i < len(expr.expressions):
                    buf.append("{")
                    buf.append(self._emit_expr(expr.expressions[i]))
                    buf.append("}")
            buf.append("`")
            return "".join(buf)

        if isinstance(expr, VarargExpr):
            return "..."

        if isinstance(expr, IdentifierExpr):
            return expr.name

        if isinstance(expr, ParenExpr):
            inner = expr.expr
            if preserve_multiret_paren and isinstance(inner, (CallExpr, MethodCallExpr, VarargExpr)):
                return f"({self._emit_expr(inner)})"
            if isinstance(inner, ParenExpr):
                return self._emit_expr(inner, preserve_multiret_paren=preserve_multiret_paren)
            return self._emit_expr(inner)

        if isinstance(expr, UnaryExpr):
            operand = expr.operand
            op_str = self._emit_expr(operand)
            operand_prec = self._expr_precedence(operand)
            need_parens = operand_prec < _UNARY_PREC
            if expr.op == "-" and op_str.startswith("-"):
                need_parens = True
            if expr.op == "~" and op_str.startswith("~"):
                need_parens = True
            if need_parens:
                op_str = f"({op_str})"
            space = " " if expr.op == "not" else ""
            return f"{expr.op}{space}{op_str}"

        if isinstance(expr, BinaryExpr):
            prec, is_right = _BIN_PREC[expr.op]
            left_prec = self._expr_precedence(expr.left)
            right_prec = self._expr_precedence(expr.right)

            left_str = self._emit_expr(expr.left)
            if (is_right and left_prec <= prec) or (not is_right and left_prec < prec):
                left_str = f"({left_str})"

            right_str = self._emit_expr(expr.right)
            if (is_right and right_prec < prec) or (not is_right and right_prec <= prec):
                right_str = f"({right_str})"

            return f"{left_str} {expr.op} {right_str}"

        if isinstance(expr, TypeCastExpr):
            inner_s = self._emit_expr(expr.expr)
            if self._expr_precedence(expr.expr) < _CAST_PREC:
                inner_s = f"({inner_s})"
            return f"{inner_s} :: {self._emit_type(expr.type_annotation)}"

        if isinstance(expr, IndexExpr):
            return f"{self._emit_prefix_base(expr.base)}[{self._emit_expr(expr.index)}]"

        if isinstance(expr, MemberExpr):
            base_s = self._emit_prefix_base(expr.base)
            if _is_valid_lua_ident(expr.member):
                return f"{base_s}.{expr.member}"
            key_s = format_lua_bytes(expr.member.encode("utf-8"), quote='"')
            return f"{base_s}[{key_s}]"

        if isinstance(expr, CallExpr):
            callee_s = self._emit_prefix_base(expr.callee)
            args_s = self._emit_expr_list(expr.args, multi_tail=True) if expr.args else ""
            return f"{callee_s}({args_s})"

        if isinstance(expr, MethodCallExpr):
            recv_s = self._emit_prefix_base(expr.receiver)
            args_s = self._emit_expr_list(expr.args, multi_tail=True) if expr.args else ""
            return f"{recv_s}:{expr.method}({args_s})"

        if isinstance(expr, TableConstructorExpr):
            if not expr.fields:
                return "{}"
            parts: list[str] = []
            last_idx = len(expr.fields) - 1
            for i, fld in enumerate(expr.fields):
                parts.append(self._emit_table_field(fld, multi_tail=(i == last_idx)))
            return "{" + ", ".join(parts) + "}"

        if isinstance(expr, FunctionExpr):
            attrs = (" ".join(expr.attributes) + " ") if expr.attributes else ""
            sig, body_lines, end_line = self._emit_function_parts(expr.body, indent=0)
            if not body_lines:
                return f"{attrs}function{sig} end"
            inner = "\n".join(self.indent_unit + ln for ln in body_lines)
            return f"{attrs}function{sig}\n{inner}\n{end_line.strip()}"

        if isinstance(expr, IfExpr):
            clauses_s = []
            for idx, c in enumerate(expr.clauses):
                kw = "if" if idx == 0 else "elseif"
                clauses_s.append(f"{kw} {self._emit_expr(c.condition)} then {self._emit_expr(c.expr)}")
            clauses_s.append(f"else {self._emit_expr(expr.else_expr)}")
            return " ".join(clauses_s)

        raise TypeError(f"Unsupported expression AST node: {type(expr).__name__}")

    def _emit_table_field(self, fld: TableField, *, multi_tail: bool) -> str:
        val_s = self._emit_expr(fld.value, preserve_multiret_paren=(multi_tail and fld.key is None))
        if fld.key is None:
            return val_s
        if fld.is_name_key and isinstance(fld.key, StringLiteral):
            txt = fld.key.as_utf8_text()
            if txt is not None and _is_valid_lua_ident(txt):
                return f"{txt} = {val_s}"
        return f"[{self._emit_expr(fld.key)}] = {val_s}"


def generate_source(chunk: Chunk, settings: EngineSettings | None = None) -> str:
    """Convenience function to render an AST Chunk to Lua/Luau code."""
    return SourceGenerator(settings=settings).generate(chunk)
