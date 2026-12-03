"""AST node classes, serialization, cloning, and visitors for Lua & Luau."""

from __future__ import annotations

from dataclasses import dataclass, field, fields, is_dataclass
from typing import Any

from core.errors import SourceSpan


@dataclass(slots=True)
class ASTNode:
    """Base AST node."""

    span: SourceSpan | None = field(default=None, repr=False, kw_only=True)


@dataclass(slots=True)
class TypeNode(ASTNode):
    """Base node for Luau type annotations."""


@dataclass(slots=True)
class RawTypeNode(TypeNode):
    """Preserved Luau type annotation captured as normalized token text."""

    text: str = ""


@dataclass(slots=True)
class LocalName(ASTNode):
    """Declared local name or parameter with optional Luau type annotation."""

    name: str
    type_annotation: TypeNode | None = None


@dataclass(slots=True)
class Statement(ASTNode):
    """Base AST statement."""


@dataclass(slots=True)
class Expr(ASTNode):
    """Base AST expression."""


@dataclass(slots=True)
class Block(ASTNode):
    """Sequence of statements."""

    statements: list[Statement] = field(default_factory=list)


@dataclass(slots=True)
class Chunk(ASTNode):
    """Top-level Lua/Luau compilation unit."""

    body: Block


@dataclass(slots=True)
class FunctionName(ASTNode):
    """Function declaration name such as `a.b.c` or `a.b:method`."""

    parts: list[str]
    method: str | None = None


@dataclass(slots=True)
class FunctionBody(ASTNode):
    """Function signature and body block."""

    params: list[LocalName]
    has_vararg: bool = False
    vararg_type: TypeNode | None = None
    return_type: TypeNode | None = None
    generics: list[str] = field(default_factory=list)
    body: Block = field(default_factory=Block)


# ---------------------------------------------------------------------------
# Statements
# ---------------------------------------------------------------------------


@dataclass(slots=True)
class EmptyStmt(Statement):
    """Explicit semicolon empty statement."""


@dataclass(slots=True)
class DoStmt(Statement):
    """`do ... end` block statement."""

    body: Block


@dataclass(slots=True)
class AssignStmt(Statement):
    """Assignment `var1, var2 = expr1, expr2`."""

    targets: list[Expr]
    values: list[Expr]


@dataclass(slots=True)
class CompoundAssignStmt(Statement):
    """Luau compound assignment `target op= value`."""

    target: Expr
    op: str
    value: Expr


@dataclass(slots=True)
class LocalStmt(Statement):
    """`local a, b = e1, e2` declaration."""

    names: list[LocalName]
    values: list[Expr] = field(default_factory=list)


@dataclass(slots=True)
class FunctionDeclStmt(Statement):
    """`function name(...) ... end` or `local function name(...) ... end`."""

    name: FunctionName
    body: FunctionBody
    is_local: bool = False
    attributes: list[str] = field(default_factory=list)


@dataclass(slots=True)
class CallStmt(Statement):
    """Function or method call used as a statement."""

    call: CallExpr | MethodCallExpr


@dataclass(slots=True)
class IfClause(ASTNode):
    """A single `if` or `elseif` branch."""

    condition: Expr
    body: Block


@dataclass(slots=True)
class IfStmt(Statement):
    """`if ... then ... elseif ... then ... else ... end`."""

    clauses: list[IfClause]
    else_body: Block | None = None


@dataclass(slots=True)
class WhileStmt(Statement):
    """`while cond do ... end`."""

    condition: Expr
    body: Block


@dataclass(slots=True)
class RepeatStmt(Statement):
    """`repeat ... until cond`."""

    body: Block
    condition: Expr


@dataclass(slots=True)
class NumericForStmt(Statement):
    """`for i = start, stop [, step] do ... end`."""

    var: LocalName
    start: Expr
    stop: Expr
    step: Expr | None
    body: Block


@dataclass(slots=True)
class GenericForStmt(Statement):
    """`for k, v in iter1, ... do ... end`."""

    vars: list[LocalName]
    iterators: list[Expr]
    body: Block


@dataclass(slots=True)
class ReturnStmt(Statement):
    """`return [expr1, ...]`."""

    values: list[Expr] = field(default_factory=list)


@dataclass(slots=True)
class BreakStmt(Statement):
    """`break`."""


@dataclass(slots=True)
class ContinueStmt(Statement):
    """Luau `continue`."""


@dataclass(slots=True)
class GotoStmt(Statement):
    """Lua 5.2+ `goto label`."""

    label: str


@dataclass(slots=True)
class LabelStmt(Statement):
    """Lua 5.2+ `::label::`."""

    name: str


@dataclass(slots=True)
class TypeAliasStmt(Statement):
    """Luau `[export] type Name<...> = Type`."""

    name: str
    generics: list[str]
    type_value: TypeNode
    exported: bool = False


# ---------------------------------------------------------------------------
# Expressions
# ---------------------------------------------------------------------------


@dataclass(slots=True)
class NilLiteral(Expr):
    """`nil`."""


@dataclass(slots=True)
class BooleanLiteral(Expr):
    """`true` or `false`."""

    value: bool


@dataclass(slots=True)
class NumberLiteral(Expr):
    """Numeric literal."""

    value: int | float
    raw: str = ""
    is_hex: bool = False
    is_bin: bool = False


@dataclass(slots=True)
class StringLiteral(Expr):
    """String literal preserving exact Lua raw bytes."""

    raw_bytes: bytes
    raw_text: str = ""
    quote_style: str = "short"  # "short" | "long"
    long_level: int = 0

    def as_utf8_text(self) -> str | None:
        try:
            return self.raw_bytes.decode("utf-8")
        except UnicodeDecodeError:
            return None


@dataclass(slots=True)
class InterpStringExpr(Expr):
    """Luau backtick interpolated string `` `a{x}b` ``."""

    parts: list[bytes]
    expressions: list[Expr]


@dataclass(slots=True)
class VarargExpr(Expr):
    """`...`."""


@dataclass(slots=True)
class IdentifierExpr(Expr):
    """Variable identifier reference."""

    name: str


@dataclass(slots=True)
class ParenExpr(Expr):
    """Explicit parenthesized expression `(expr)` (preserves multi-return truncation)."""

    expr: Expr


@dataclass(slots=True)
class UnaryExpr(Expr):
    """Unary operation `op operand`."""

    op: str
    operand: Expr


@dataclass(slots=True)
class BinaryExpr(Expr):
    """Binary operation `left op right`."""

    op: str
    left: Expr
    right: Expr


@dataclass(slots=True)
class IndexExpr(Expr):
    """Bracket indexing `base[index]`."""

    base: Expr
    index: Expr


@dataclass(slots=True)
class MemberExpr(Expr):
    """Dot indexing `base.member`."""

    base: Expr
    member: str


@dataclass(slots=True)
class CallExpr(Expr):
    """Function call `callee(arg1, ...)`."""

    callee: Expr
    args: list[Expr] = field(default_factory=list)


@dataclass(slots=True)
class MethodCallExpr(Expr):
    """Method call `receiver:method(arg1, ...)`."""

    receiver: Expr
    method: str
    args: list[Expr] = field(default_factory=list)


@dataclass(slots=True)
class TableField(ASTNode):
    """Field inside a table constructor."""

    value: Expr
    key: Expr | None = None
    is_name_key: bool = False


@dataclass(slots=True)
class TableConstructorExpr(Expr):
    """Table constructor `{ ... }`."""

    fields: list[TableField] = field(default_factory=list)


@dataclass(slots=True)
class FunctionExpr(Expr):
    """Anonymous function `function(...) ... end`."""

    body: FunctionBody
    attributes: list[str] = field(default_factory=list)


@dataclass(slots=True)
class IfExprClause(ASTNode):
    """Branch inside a Luau `if` expression."""

    condition: Expr
    expr: Expr


@dataclass(slots=True)
class IfExpr(Expr):
    """Luau `if cond then e1 elseif c2 then e2 else e3` expression."""

    clauses: list[IfExprClause]
    else_expr: Expr


@dataclass(slots=True)
class TypeCastExpr(Expr):
    """Luau `expr :: Type` type assertion expression."""

    expr: Expr
    type_annotation: TypeNode


# ---------------------------------------------------------------------------
# Traversal, transformation, cloning, and JSON serialization
# ---------------------------------------------------------------------------


class NodeVisitor:
    """Base AST visitor dispatching by node class name."""

    def visit(self, node: ASTNode | None) -> Any:
        if node is None:
            return None
        method_name = f"visit_{type(node).__name__}"
        visitor = getattr(self, method_name, self.generic_visit)
        return visitor(node)

    def generic_visit(self, node: ASTNode) -> Any:
        for f in fields(node):
            if f.name == "span":
                continue
            val = getattr(node, f.name)
            if isinstance(val, ASTNode):
                self.visit(val)
            elif isinstance(val, list):
                for item in val:
                    if isinstance(item, ASTNode):
                        self.visit(item)
        return None


class NodeTransformer:
    """Base AST rewriter returning transformed nodes (or lists for statement expansion)."""

    def visit(self, node: ASTNode | None) -> Any:
        if node is None:
            return None
        method_name = f"visit_{type(node).__name__}"
        visitor = getattr(self, method_name, self.generic_visit)
        return visitor(node)

    def generic_visit(self, node: ASTNode) -> Any:
        for f in fields(node):
            if f.name == "span":
                continue
            val = getattr(node, f.name)
            if isinstance(val, ASTNode):
                setattr(node, f.name, self.visit(val))
            elif isinstance(val, list):
                new_list: list[Any] = []
                for item in val:
                    if isinstance(item, ASTNode):
                        res = self.visit(item)
                        if res is None:
                            continue
                        if isinstance(res, list):
                            new_list.extend(res)
                        else:
                            new_list.append(res)
                    else:
                        new_list.append(item)
                setattr(node, f.name, new_list)
        return node


_FIELDS_CACHE: dict[type, tuple] = {}


def _clone_value(value: Any) -> Any:
    """Recursive clone specialized for slots dataclasses (much faster than deepcopy)."""
    t = type(value)
    if t is list:
        return [_clone_value(v) for v in value]
    if t is tuple:
        return tuple(_clone_value(v) for v in value)
    if t is dict:
        return {_clone_value(k): _clone_value(v) for k, v in value.items()}
    if is_dataclass(value):
        flds = _FIELDS_CACHE.get(t)
        if flds is None:
            flds = tuple(f for f in fields(value) if f.init)
            _FIELDS_CACHE[t] = flds
        kwargs = {f.name: _clone_value(getattr(value, f.name)) for f in flds}
        return t(**kwargs)
    return value


def clone_ast(node: ASTNode) -> Any:
    """Deep-copy an AST node safely."""
    return _clone_value(node)


def ast_to_dict(node: Any) -> Any:
    """Convert an AST node into a JSON-serializable dict."""
    if isinstance(node, bytes):
        try:
            return {"__bytes_utf8__": node.decode("utf-8")}
        except UnicodeDecodeError:
            return {"__bytes_hex__": node.hex()}
    if isinstance(node, SourceSpan):
        return str(node)
    if is_dataclass(node):
        result: dict[str, Any] = {"type": type(node).__name__}
        for f in fields(node):
            if f.name == "span":
                continue
            val = getattr(node, f.name)
            result[f.name] = ast_to_dict(val)
        return result
    if isinstance(node, list):
        return [ast_to_dict(item) for item in node]
    return node
