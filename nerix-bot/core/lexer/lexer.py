"""Full Lua (5.1-5.4) and Luau lexer with accurate source tracking."""

from __future__ import annotations

from dataclasses import dataclass, field

from core.errors import LexerError, SourcePosition, SourceSpan
from core.lexer.tokens import KEYWORDS, Token, TokenType


@dataclass(slots=True)
class LexResult:
    """Result of tokenizing a Lua/Luau source file."""

    tokens: list[Token]
    comments: list[Token] = field(default_factory=list)
    dialect_hints: set[str] = field(default_factory=set)
    had_shebang: bool = False


_HEX_CHARS = set("0123456789abcdefABCDEF")


class Lexer:
    """Deterministic, zero-execution Lua & Luau lexer."""

    def __init__(self, source: str) -> None:
        self.source = source
        self.length = len(source)
        self.offset = 0
        self.line = 1
        self.column = 1
        # Tracks brace nesting depth inside Luau interpolated strings: `...{expr}...`
        self._interp_brace_stack: list[int] = []
        self._dialect_hints: set[str] = set()

    def _pos(self) -> SourcePosition:
        return SourcePosition(line=self.line, column=self.column, offset=self.offset)

    def _peek(self, ahead: int = 0) -> str:
        idx = self.offset + ahead
        if idx >= self.length:
            return ""
        return self.source[idx]

    def _advance(self, count: int = 1) -> str:
        out_chars: list[str] = []
        for _ in range(count):
            if self.offset >= self.length:
                break
            ch = self.source[self.offset]
            self.offset += 1
            if ch == "\n":
                self.line += 1
                self.column = 1
            else:
                self.column += 1
            out_chars.append(ch)
        return "".join(out_chars)

    def _snippet_at(self, pos: SourcePosition) -> str:
        lines = self.source.splitlines()
        if 1 <= pos.line <= len(lines):
            line_text = lines[pos.line - 1]
            caret = " " * max(0, pos.column - 1) + "^"
            return f"{line_text}\n  {caret}"
        return ""

    def _error(self, message: str, pos: SourcePosition | None = None) -> LexerError:
        p = pos or self._pos()
        return LexerError(message, position=p, snippet=self._snippet_at(p))

    def _skip_whitespace(self) -> None:
        while self.offset < self.length:
            ch = self.source[self.offset]
            if ch in (" ", "\t", "\r", "\n", "\v", "\f"):
                self._advance()
            else:
                break

    def _match_long_bracket_open(self) -> int | None:
        """If current pos starts `[=*[`, return number of `=`, else None."""
        if self._peek(0) != "[":
            return None
        idx = 1
        while self._peek(idx) == "=":
            idx += 1
        if self._peek(idx) == "[":
            return idx - 1
        return None

    def _consume_long_content(self, level: int, start_pos: SourcePosition) -> str:
        # Consume `[` + `=`*level + `[`
        self._advance(level + 2)
        # Lua rule: immediately following newline is discarded
        if self._peek(0) == "\r" and self._peek(1) == "\n":
            self._advance(2)
        elif self._peek(0) in ("\n", "\r"):
            self._advance(1)

        buf: list[str] = []
        closing = "]" + ("=" * level) + "]"
        close_len = len(closing)
        while self.offset < self.length:
            if self.source.startswith(closing, self.offset):
                self._advance(close_len)
                return "".join(buf)
            ch = self._peek(0)
            if ch == "\r":
                self._advance()
                if self._peek(0) == "\n":
                    self._advance()
                buf.append("\n")
            else:
                buf.append(self._advance())
        raise self._error(f"Unterminated long bracket (level {level})", start_pos)

    def _scan_comment(self, start_pos: SourcePosition) -> Token:
        self._advance(2)  # --
        level = self._match_long_bracket_open()
        if level is not None:
            start_off = start_pos.offset
            self._consume_long_content(level, start_pos)
            lexeme = self.source[start_off : self.offset]
            return Token(
                type=TokenType.COMMENT,
                lexeme=lexeme,
                span=SourceSpan(start_pos, self._pos()),
                long_bracket_level=level,
            )
        start_off = start_pos.offset
        while self.offset < self.length and self._peek(0) not in ("\n", "\r"):
            self._advance()
        lexeme = self.source[start_off : self.offset]
        return Token(
            type=TokenType.COMMENT,
            lexeme=lexeme,
            span=SourceSpan(start_pos, self._pos()),
        )

    def _scan_escape_bytes(self, start_pos: SourcePosition, *, allow_interp_braces: bool = False) -> bytes:
        """Consume an escape sequence after `\\` has been matched (not yet consumed)."""
        self._advance()  # consume '\'
        if self.offset >= self.length:
            raise self._error("Unterminated escape sequence in string", start_pos)
        esc = self._peek(0)
        simple_map = {
            "a": b"\a",
            "b": b"\b",
            "f": b"\f",
            "n": b"\n",
            "r": b"\r",
            "t": b"\t",
            "v": b"\v",
            "\\": b"\\",
            '"': b'"',
            "'": b"'",
        }
        if esc in simple_map:
            self._advance()
            return simple_map[esc]
        if allow_interp_braces and esc in ("{", "}", "`"):
            self._advance()
            return esc.encode("ascii")
        if esc == "\r":
            self._advance()
            if self._peek(0) == "\n":
                self._advance()
            return b"\n"
        if esc == "\n":
            self._advance()
            return b"\n"
        if esc == "z":
            self._advance()
            self._skip_whitespace()
            return b""
        if esc == "x":
            self._advance()
            h1, h2 = self._peek(0), self._peek(1)
            if h1 not in _HEX_CHARS or h2 not in _HEX_CHARS:
                raise self._error("Hexadecimal escape '\\x' requires two hex digits")
            self._advance(2)
            return bytes([int(h1 + h2, 16)])
        if esc == "u":
            self._advance()
            if self._peek(0) != "{":
                raise self._error("Unicode escape '\\u' requires '{...}'")
            self._advance()
            hex_digits: list[str] = []
            while self.offset < self.length and self._peek(0) != "}":
                ch = self._peek(0)
                if ch not in _HEX_CHARS:
                    raise self._error(f"Invalid hex digit {ch!r} in unicode escape")
                hex_digits.append(self._advance())
            if self._peek(0) != "}":
                raise self._error("Unterminated '\\u{...}' unicode escape")
            self._advance()
            if not hex_digits:
                raise self._error("Empty '\\u{}' unicode escape")
            codepoint = int("".join(hex_digits), 16)
            if codepoint > 0x10FFFF:
                raise self._error(f"Unicode codepoint 0x{codepoint:X} out of range")
            # Encode directly to UTF-8 bytes without surrogate issues unless explicitly surrogate
            try:
                return chr(codepoint).encode("utf-8")
            except UnicodeEncodeError as exc:
                raise self._error(f"Invalid unicode codepoint 0x{codepoint:X}") from exc
        if esc.isdigit():
            digits: list[str] = []
            for _ in range(3):
                if self._peek(0).isdigit():
                    digits.append(self._advance())
                else:
                    break
            val = int("".join(digits), 10)
            if val > 255:
                raise self._error(f"Decimal escape \\{val} exceeds 255")
            return bytes([val])

        raise self._error(f"Invalid escape sequence '\\{esc}'")

    def _scan_short_string(self, quote: str, start_pos: SourcePosition) -> Token:
        start_off = start_pos.offset
        self._advance()  # opening quote
        out = bytearray()
        while self.offset < self.length:
            ch = self._peek(0)
            if ch == quote:
                self._advance()
                lexeme = self.source[start_off : self.offset]
                return Token(
                    type=TokenType.STRING,
                    lexeme=lexeme,
                    span=SourceSpan(start_pos, self._pos()),
                    raw_bytes=bytes(out),
                )
            if ch in ("\n", "\r"):
                raise self._error("Unfinished string literal before newline", start_pos)
            if ch == "\\":
                out.extend(self._scan_escape_bytes(start_pos))
            else:
                out.extend(self._advance().encode("utf-8"))
        raise self._error("Unterminated string literal", start_pos)

    def _scan_interp_segment(self, *, is_start: bool, start_pos: SourcePosition) -> Token:
        """Scan either from opening backtick or resuming after `}` in Luau interpolated string."""
        self._dialect_hints.add("luau_interp_string")
        start_off = start_pos.offset
        if is_start:
            self._advance()  # consume opening `
        out = bytearray()
        while self.offset < self.length:
            ch = self._peek(0)
            if ch == "`":
                self._advance()
                tok_type = TokenType.INTERP_SIMPLE if is_start else TokenType.INTERP_END
                return Token(
                    type=tok_type,
                    lexeme=self.source[start_off : self.offset],
                    span=SourceSpan(start_pos, self._pos()),
                    raw_bytes=bytes(out),
                )
            if ch == "{":
                self._advance()
                self._interp_brace_stack.append(1)
                tok_type = TokenType.INTERP_BEGIN if is_start else TokenType.INTERP_MID
                return Token(
                    type=tok_type,
                    lexeme=self.source[start_off : self.offset],
                    span=SourceSpan(start_pos, self._pos()),
                    raw_bytes=bytes(out),
                )
            if ch in ("\n", "\r"):
                raise self._error("Unfinished interpolated string literal before newline", start_pos)
            if ch == "\\":
                out.extend(self._scan_escape_bytes(start_pos, allow_interp_braces=True))
            else:
                out.extend(self._advance().encode("utf-8"))
        raise self._error("Unterminated interpolated string literal", start_pos)

    def _scan_number(self, start_pos: SourcePosition) -> Token:
        start_off = start_pos.offset
        is_hex = False
        is_bin = False

        if self._peek(0) == "0" and self._peek(1) in ("x", "X"):
            is_hex = True
            self._advance(2)
            has_digits = False
            while self._peek(0) in _HEX_CHARS or self._peek(0) == "_":
                ch = self._advance()
                if ch == "_":
                    self._dialect_hints.add("luau_digit_separator")
                else:
                    has_digits = True
            has_dot = False
            if self._peek(0) == "." and self._peek(1) != ".":
                has_dot = True
                self._advance()
                while self._peek(0) in _HEX_CHARS or self._peek(0) == "_":
                    ch = self._advance()
                    if ch == "_":
                        self._dialect_hints.add("luau_digit_separator")
                    else:
                        has_digits = True
            if not has_digits:
                raise self._error("Malformed hexadecimal number", start_pos)
            has_exp = False
            if self._peek(0) in ("p", "P"):
                has_exp = True
                self._advance()
                if self._peek(0) in ("+", "-"):
                    self._advance()
                exp_digits = False
                while self._peek(0).isdigit() or self._peek(0) == "_":
                    ch = self._advance()
                    if ch != "_":
                        exp_digits = True
                if not exp_digits:
                    raise self._error("Malformed hexadecimal float exponent", start_pos)
            lexeme = self.source[start_off : self.offset]
            clean = lexeme.replace("_", "")
            val: int | float = float.fromhex(clean) if (has_dot or has_exp) else int(clean, 16)
            return Token(
                type=TokenType.NUMBER,
                lexeme=lexeme,
                span=SourceSpan(start_pos, self._pos()),
                number_value=val,
                is_hex_number=True,
            )

        if self._peek(0) == "0" and self._peek(1) in ("b", "B"):
            is_bin = True
            self._dialect_hints.add("luau_binary_literal")
            self._advance(2)
            has_digits = False
            while self._peek(0) in ("0", "1", "_"):
                ch = self._advance()
                if ch != "_":
                    has_digits = True
            if not has_digits:
                raise self._error("Malformed binary number literal", start_pos)
            lexeme = self.source[start_off : self.offset]
            return Token(
                type=TokenType.NUMBER,
                lexeme=lexeme,
                span=SourceSpan(start_pos, self._pos()),
                number_value=int(lexeme.replace("_", ""), 2),
                is_bin_number=is_bin,
            )

        # Decimal integer or float
        is_float = False
        while self._peek(0).isdigit() or self._peek(0) == "_":
            ch = self._advance()
            if ch == "_":
                self._dialect_hints.add("luau_digit_separator")
        if self._peek(0) == "." and self._peek(1) != ".":
            is_float = True
            self._advance()
            while self._peek(0).isdigit() or self._peek(0) == "_":
                ch = self._advance()
                if ch == "_":
                    self._dialect_hints.add("luau_digit_separator")
        if self._peek(0) in ("e", "E"):
            is_float = True
            self._advance()
            if self._peek(0) in ("+", "-"):
                self._advance()
            exp_digits = False
            while self._peek(0).isdigit() or self._peek(0) == "_":
                ch = self._advance()
                if ch != "_":
                    exp_digits = True
            if not exp_digits:
                raise self._error("Malformed numeric exponent", start_pos)

        lexeme = self.source[start_off : self.offset]
        clean = lexeme.replace("_", "")
        val = float(clean) if is_float else int(clean, 10)
        return Token(
            type=TokenType.NUMBER,
            lexeme=lexeme,
            span=SourceSpan(start_pos, self._pos()),
            number_value=val,
            is_hex_number=is_hex,
            is_bin_number=is_bin,
        )

    def _scan_identifier(self, start_pos: SourcePosition) -> Token:
        start_off = start_pos.offset
        while self.offset < self.length:
            ch = self._peek(0)
            if ch.isalnum() or ch == "_":
                self._advance()
            else:
                break
        lexeme = self.source[start_off : self.offset]
        tok_type = KEYWORDS.get(lexeme, TokenType.IDENTIFIER)
        return Token(
            type=tok_type,
            lexeme=lexeme,
            span=SourceSpan(start_pos, self._pos()),
        )

    def tokenize(self) -> LexResult:
        tokens: list[Token] = []
        comments: list[Token] = []
        had_shebang = False

        # Support optional Unix shebang on first line
        if self.source.startswith("#!"):
            had_shebang = True
            while self.offset < self.length and self._peek(0) not in ("\n", "\r"):
                self._advance()

        while self.offset < self.length:
            self._skip_whitespace()
            if self.offset >= self.length:
                break

            start_pos = self._pos()
            ch = self._peek(0)

            # Comments
            if ch == "-" and self._peek(1) == "-":
                comments.append(self._scan_comment(start_pos))
                continue

            # Long strings
            if ch == "[":
                level = self._match_long_bracket_open()
                if level is not None:
                    start_off = start_pos.offset
                    decoded = self._consume_long_content(level, start_pos)
                    lexeme = self.source[start_off : self.offset]
                    tokens.append(
                        Token(
                            type=TokenType.LONG_STRING,
                            lexeme=lexeme,
                            span=SourceSpan(start_pos, self._pos()),
                            raw_bytes=decoded.encode("utf-8"),
                            long_bracket_level=level,
                        )
                    )
                    continue

            # Short strings
            if ch in ('"', "'"):
                tokens.append(self._scan_short_string(ch, start_pos))
                continue

            # Luau interpolated strings
            if ch == "`":
                tokens.append(self._scan_interp_segment(is_start=True, start_pos=start_pos))
                continue

            # Numbers
            if ch.isdigit() or (ch == "." and self._peek(1).isdigit()):
                tokens.append(self._scan_number(start_pos))
                continue

            # Identifiers & keywords
            if ch.isalpha() or ch == "_":
                tokens.append(self._scan_identifier(start_pos))
                continue

            # Track interpolated-expression brace matching
            if ch == "{" and self._interp_brace_stack:
                self._interp_brace_stack[-1] += 1
            elif ch == "}" and self._interp_brace_stack:
                self._interp_brace_stack[-1] -= 1
                if self._interp_brace_stack[-1] == 0:
                    self._interp_brace_stack.pop()
                    self._advance()  # consume '}'
                    tokens.append(self._scan_interp_segment(is_start=False, start_pos=start_pos))
                    continue

            # Multi-char operators
            three = self.source[self.offset : self.offset + 3]
            if three == "...":
                self._advance(3)
                tokens.append(Token(TokenType.VARARG, "...", SourceSpan(start_pos, self._pos())))
                continue
            if three == "//=":
                self._advance(3)
                self._dialect_hints.add("luau_compound_assign")
                tokens.append(Token(TokenType.DOUBLE_SLASH_ASSIGN, "//=", SourceSpan(start_pos, self._pos())))
                continue
            if three == "..=":
                self._advance(3)
                self._dialect_hints.add("luau_compound_assign")
                tokens.append(Token(TokenType.CONCAT_ASSIGN, "..=", SourceSpan(start_pos, self._pos())))
                continue

            two = self.source[self.offset : self.offset + 2]
            two_map: dict[str, TokenType] = {
                "//": TokenType.DOUBLE_SLASH,
                "<<": TokenType.SHIFT_LEFT,
                ">>": TokenType.SHIFT_RIGHT,
                "==": TokenType.EQ,
                "~=": TokenType.NEQ,
                "<=": TokenType.LE,
                ">=": TokenType.GE,
                "+=": TokenType.PLUS_ASSIGN,
                "-=": TokenType.MINUS_ASSIGN,
                "*=": TokenType.STAR_ASSIGN,
                "/=": TokenType.SLASH_ASSIGN,
                "%=": TokenType.PERCENT_ASSIGN,
                "^=": TokenType.CARET_ASSIGN,
                "..": TokenType.CONCAT,
                "::": TokenType.DOUBLE_COLON,
                "->": TokenType.ARROW,
            }
            if two in two_map:
                self._advance(2)
                if two in ("+=", "-=", "*=", "/=", "%=", "^="):
                    self._dialect_hints.add("luau_compound_assign")
                elif two == "->":
                    self._dialect_hints.add("luau_type_syntax")
                elif two in ("<<", ">>"):
                    self._dialect_hints.add("lua53_bitwise")
                tokens.append(Token(two_map[two], two, SourceSpan(start_pos, self._pos())))
                continue

            one_map: dict[str, TokenType] = {
                "+": TokenType.PLUS,
                "-": TokenType.MINUS,
                "*": TokenType.STAR,
                "/": TokenType.SLASH,
                "%": TokenType.PERCENT,
                "^": TokenType.CARET,
                "#": TokenType.HASH,
                "&": TokenType.AMPERSAND,
                "|": TokenType.PIPE,
                "~": TokenType.TILDE,
                "<": TokenType.LT,
                ">": TokenType.GT,
                "=": TokenType.ASSIGN,
                "(": TokenType.LPAREN,
                ")": TokenType.RPAREN,
                "{": TokenType.LBRACE,
                "}": TokenType.RBRACE,
                "[": TokenType.LBRACKET,
                "]": TokenType.RBRACKET,
                ";": TokenType.SEMICOLON,
                ":": TokenType.COLON,
                ",": TokenType.COMMA,
                ".": TokenType.DOT,
                "?": TokenType.QUESTION,
                "@": TokenType.AT,
            }
            if ch in one_map:
                self._advance(1)
                if ch == "@":
                    self._dialect_hints.add("luau_attribute")
                tokens.append(Token(one_map[ch], ch, SourceSpan(start_pos, self._pos())))
                continue

            raise self._error(f"Unexpected character {ch!r}", start_pos)

        eof_pos = self._pos()
        tokens.append(Token(TokenType.EOF, "", SourceSpan(eof_pos, eof_pos)))
        return LexResult(
            tokens=tokens,
            comments=comments,
            dialect_hints=self._dialect_hints,
            had_shebang=had_shebang,
        )


def tokenize(source: str) -> LexResult:
    """Convenience wrapper to tokenize Lua/Luau source code."""
    return Lexer(source).tokenize()
