"""Tests for Lua and Luau lexical analysis."""

from __future__ import annotations

import unittest

from core.errors import LexerError
from core.lexer import TokenType, tokenize


class TestLexer(unittest.TestCase):
    def test_numbers_and_concat_edge_case(self) -> None:
        res = tokenize("1..2 0x10 0x1.8p2 0b1010_0101 1_000_000 .5 1.")
        nums = [t for t in res.tokens if t.type == TokenType.NUMBER]
        self.assertEqual([t.number_value for t in nums], [1, 2, 16, 6.0, 0b10100101, 1000000, 0.5, 1.0])
        self.assertIn(TokenType.CONCAT, [t.type for t in res.tokens])
        self.assertIn("luau_binary_literal", res.dialect_hints)
        self.assertIn("luau_digit_separator", res.dialect_hints)

    def test_strings_and_escapes(self) -> None:
        res = tokenize(r'"\072\x65\u{6c}lo\z   \n\0051"')
        tok = res.tokens[0]
        self.assertEqual(tok.type, TokenType.STRING)
        self.assertEqual(tok.raw_bytes, b"Hello\n\x051")

    def test_binary_bytes_preserved_in_string(self) -> None:
        res = tokenize(r'"\000\255\128"')
        self.assertEqual(res.tokens[0].raw_bytes, b"\x00\xff\x80")

    def test_long_strings_and_comments(self) -> None:
        src = "-- short\n--[=[ long\ncomment ]=]\nlocal s = [==[\nline1\r\nline2]==]"
        res = tokenize(src)
        self.assertEqual(len(res.comments), 2)
        long_toks = [t for t in res.tokens if t.type == TokenType.LONG_STRING]
        self.assertEqual(len(long_toks), 1)
        self.assertEqual(long_toks[0].raw_bytes, b"line1\nline2")

    def test_luau_interpolated_strings_with_nested_braces(self) -> None:
        src = r'`hi { ({a = 1}).a } and \{escaped\} end`'
        res = tokenize(src)
        types = [t.type for t in res.tokens[:-1]]
        self.assertEqual(types[0], TokenType.INTERP_BEGIN)
        self.assertEqual(types[-1], TokenType.INTERP_END)
        self.assertEqual(res.tokens[0].raw_bytes, b"hi ")
        self.assertEqual(res.tokens[-2].raw_bytes, b" and {escaped} end")

    def test_shebang_and_luau_tokens(self) -> None:
        src = "#!/usr/bin/env lua\nx += 1 :: number -> boolean"
        res = tokenize(src)
        self.assertTrue(res.had_shebang)
        types = [t.type for t in res.tokens[:-1]]
        self.assertIn(TokenType.PLUS_ASSIGN, types)
        self.assertIn(TokenType.DOUBLE_COLON, types)
        self.assertIn(TokenType.ARROW, types)

    def test_lexer_errors(self) -> None:
        with self.assertRaises(LexerError):
            tokenize(r'"\300"')
        with self.assertRaises(LexerError):
            tokenize('"unterminated')
        with self.assertRaises(LexerError):
            tokenize("local x = 1 != 2")


if __name__ == "__main__":
    unittest.main()
