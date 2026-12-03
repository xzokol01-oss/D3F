"""Structured error and diagnostic types with accurate source locations."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class SourcePosition:
    """1-based line and column with 0-based character offset."""

    line: int
    column: int
    offset: int

    def __str__(self) -> str:
        return f"{self.line}:{self.column}"


@dataclass(frozen=True, slots=True)
class SourceSpan:
    """Half-open span [start, end] in source code."""

    start: SourcePosition
    end: SourcePosition

    def __str__(self) -> str:
        return f"{self.start}-{self.end}"


class DeobfuscatorError(Exception):
    """Base error for Nerix Deobfuscator."""


class SourceError(DeobfuscatorError):
    """Error tied to a specific source span."""

    def __init__(
        self,
        message: str,
        position: SourcePosition | None = None,
        snippet: str | None = None,
    ) -> None:
        self.message = message
        self.position = position
        self.snippet = snippet
        loc = f" at {position}" if position is not None else ""
        full = f"{message}{loc}"
        if snippet:
            full = f"{full}\n  {snippet}"
        super().__init__(full)


class LexerError(SourceError):
    """Lexical analysis error."""


class ParserError(SourceError):
    """Syntactic parsing error."""


class ValidationError(DeobfuscatorError):
    """AST or generated syntax validation error."""


class PipelineError(DeobfuscatorError):
    """Pipeline configuration or execution error."""
