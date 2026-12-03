"""Token types and structures for Lua (5.1-5.4) and Luau."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum, auto

from core.errors import SourceSpan


class TokenType(Enum):
    # Literals & Identifiers
    IDENTIFIER = auto()
    NUMBER = auto()
    STRING = auto()
    LONG_STRING = auto()
    INTERP_SIMPLE = auto()  # `abc`
    INTERP_BEGIN = auto()   # `abc{
    INTERP_MID = auto()     # }def{
    INTERP_END = auto()     # }ghi`

    # Keywords
    AND = auto()
    BREAK = auto()
    DO = auto()
    ELSE = auto()
    ELSEIF = auto()
    END = auto()
    FALSE = auto()
    FOR = auto()
    FUNCTION = auto()
    IF = auto()
    IN = auto()
    LOCAL = auto()
    NIL = auto()
    NOT = auto()
    OR = auto()
    REPEAT = auto()
    RETURN = auto()
    THEN = auto()
    TRUE = auto()
    UNTIL = auto()
    WHILE = auto()

    # Operators
    PLUS = auto()           # +
    MINUS = auto()          # -
    STAR = auto()           # *
    SLASH = auto()          # /
    DOUBLE_SLASH = auto()   # //
    PERCENT = auto()        # %
    CARET = auto()          # ^
    HASH = auto()           # #
    AMPERSAND = auto()      # &
    PIPE = auto()           # |
    TILDE = auto()          # ~
    SHIFT_LEFT = auto()     # <<
    SHIFT_RIGHT = auto()    # >>
    EQ = auto()             # ==
    NEQ = auto()            # ~=
    LT = auto()             # <
    LE = auto()             # <=
    GT = auto()             # >
    GE = auto()             # >=
    ASSIGN = auto()         # =
    PLUS_ASSIGN = auto()    # +=
    MINUS_ASSIGN = auto()   # -=
    STAR_ASSIGN = auto()    # *=
    SLASH_ASSIGN = auto()   # /=
    DOUBLE_SLASH_ASSIGN = auto()  # //=
    PERCENT_ASSIGN = auto() # %=
    CARET_ASSIGN = auto()   # ^=
    CONCAT_ASSIGN = auto()  # ..=
    CONCAT = auto()         # ..
    VARARG = auto()         # ...
    DOT = auto()            # .
    COLON = auto()          # :
    DOUBLE_COLON = auto()   # ::
    ARROW = auto()          # ->
    QUESTION = auto()       # ?
    AT = auto()             # @

    # Delimiters
    LPAREN = auto()         # (
    RPAREN = auto()         # )
    LBRACE = auto()         # {
    RBRACE = auto()         # }
    LBRACKET = auto()       # [
    RBRACKET = auto()       # ]
    SEMICOLON = auto()      # ;
    COMMA = auto()          # ,

    # Trivia / Meta
    COMMENT = auto()
    EOF = auto()


KEYWORDS: dict[str, TokenType] = {
    "and": TokenType.AND,
    "break": TokenType.BREAK,
    "do": TokenType.DO,
    "else": TokenType.ELSE,
    "elseif": TokenType.ELSEIF,
    "end": TokenType.END,
    "false": TokenType.FALSE,
    "for": TokenType.FOR,
    "function": TokenType.FUNCTION,
    "if": TokenType.IF,
    "in": TokenType.IN,
    "local": TokenType.LOCAL,
    "nil": TokenType.NIL,
    "not": TokenType.NOT,
    "or": TokenType.OR,
    "repeat": TokenType.REPEAT,
    "return": TokenType.RETURN,
    "then": TokenType.THEN,
    "true": TokenType.TRUE,
    "until": TokenType.UNTIL,
    "while": TokenType.WHILE,
}


@dataclass(frozen=True, slots=True)
class Token:
    """A single lexical token."""

    type: TokenType
    lexeme: str
    span: SourceSpan
    raw_bytes: bytes | None = None
    number_value: int | float | None = None
    is_hex_number: bool = False
    is_bin_number: bool = False
    long_bracket_level: int = 0

    def __repr__(self) -> str:
        return f"Token({self.type.name}, {self.lexeme!r}, {self.span.start})"
