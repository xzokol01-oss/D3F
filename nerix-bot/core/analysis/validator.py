"""Syntax and AST invariant validation."""

from __future__ import annotations

from dataclasses import dataclass, field

from core.ast.nodes import (
    Block,
    BreakStmt,
    Chunk,
    ContinueStmt,
    FunctionBody,
    GenericForStmt,
    NodeVisitor,
    NumericForStmt,
    RepeatStmt,
    ReturnStmt,
    WhileStmt,
)
from core.errors import LexerError, ParserError
from core.parser.parser import parse


@dataclass(slots=True)
class SyntaxValidationResult:
    """Outcome of static syntax and AST validation."""

    valid: bool
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    re_parsed_chunk: Chunk | None = None


class _ASTInvariantChecker(NodeVisitor):
    """Verifies structural Lua/Luau AST invariants (loop context, return placement)."""

    def __init__(self) -> None:
        self.loop_depth = 0
        self.warnings: list[str] = []
        self.errors: list[str] = []

    def visit_Block(self, node: Block) -> None:
        for idx, stmt in enumerate(node.statements):
            if isinstance(stmt, ReturnStmt) and idx != len(node.statements) - 1:
                self.errors.append("ReturnStmt must be the last statement in a Block")
            self.visit(stmt)

    def visit_WhileStmt(self, node: WhileStmt) -> None:
        self.visit(node.condition)
        self.loop_depth += 1
        self.visit(node.body)
        self.loop_depth -= 1

    def visit_RepeatStmt(self, node: RepeatStmt) -> None:
        self.loop_depth += 1
        self.visit(node.body)
        self.visit(node.condition)
        self.loop_depth -= 1

    def visit_NumericForStmt(self, node: NumericForStmt) -> None:
        self.visit(node.start)
        self.visit(node.stop)
        if node.step is not None:
            self.visit(node.step)
        self.loop_depth += 1
        self.visit(node.body)
        self.loop_depth -= 1

    def visit_GenericForStmt(self, node: GenericForStmt) -> None:
        for it in node.iterators:
            self.visit(it)
        self.loop_depth += 1
        self.visit(node.body)
        self.loop_depth -= 1

    def visit_FunctionBody(self, node: FunctionBody) -> None:
        saved = self.loop_depth
        self.loop_depth = 0
        self.visit(node.body)
        self.loop_depth = saved

    def visit_BreakStmt(self, node: BreakStmt) -> None:
        if self.loop_depth <= 0:
            self.errors.append("'break' outside of a loop")

    def visit_ContinueStmt(self, node: ContinueStmt) -> None:
        if self.loop_depth <= 0:
            self.errors.append("'continue' outside of a loop")


def validate_ast(chunk: Chunk) -> SyntaxValidationResult:
    """Validate structural invariants on an in-memory AST."""
    checker = _ASTInvariantChecker()
    checker.visit(chunk)
    return SyntaxValidationResult(
        valid=(len(checker.errors) == 0),
        errors=checker.errors,
        warnings=checker.warnings,
    )


def validate_source(source: str) -> SyntaxValidationResult:
    """Validate Lua/Luau source code by lexing, parsing, and checking AST invariants."""
    try:
        parsed = parse(source)
    except (LexerError, ParserError) as exc:
        return SyntaxValidationResult(valid=False, errors=[str(exc)])

    ast_res = validate_ast(parsed.chunk)
    return SyntaxValidationResult(
        valid=ast_res.valid,
        errors=ast_res.errors,
        warnings=ast_res.warnings,
        re_parsed_chunk=parsed.chunk,
    )
