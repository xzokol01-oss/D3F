"""Tests for Lua and Luau parser, AST, and source generation roundtripping."""

from __future__ import annotations

import unittest

from core.analysis.validator import validate_source
from core.ast.nodes import (
    BinaryExpr,
    CallStmt,
    ContinueStmt,
    EmptyStmt,
    GotoStmt,
    LocalStmt,
    ReturnStmt,
    UnaryExpr,
)
from core.errors import ParserError
from core.parser import parse
from formatter import generate_source


class TestParserAndGenerator(unittest.TestCase):
    def test_operator_precedence_and_associativity(self) -> None:
        res = parse("return -2 ^ 2, 2 ^ 3 ^ 2, 'a' .. 'b' .. 'c'")
        ret = res.chunk.body.statements[0]
        self.assertIsInstance(ret, ReturnStmt)
        e0, e1, e2 = ret.values
        # -2 ^ 2 == -(2 ^ 2)
        self.assertIsInstance(e0, UnaryExpr)
        self.assertIsInstance(e0.operand, BinaryExpr)
        self.assertEqual(e0.operand.op, "^")
        # 2 ^ 3 ^ 2 == 2 ^ (3 ^ 2)
        self.assertIsInstance(e1, BinaryExpr)
        self.assertIsInstance(e1.right, BinaryExpr)
        # 'a' .. 'b' .. 'c' == 'a' .. ('b' .. 'c')
        self.assertIsInstance(e2, BinaryExpr)
        self.assertIsInstance(e2.right, BinaryExpr)

    def test_double_unary_minus_roundtrip_avoids_comment(self) -> None:
        res = parse("local x = 5; return -(-x)")
        out = generate_source(res.chunk)
        self.assertIn("-(-x)", out)
        val = validate_source(out)
        self.assertTrue(val.valid, val.errors)

    def test_multiret_paren_preserved(self) -> None:
        res = parse("local function f() return 1, 2 end\nreturn (f())")
        out = generate_source(res.chunk)
        self.assertIn("return (f())", out)
        self.assertTrue(validate_source(out).valid)

    def test_contextual_keywords_lua_and_luau(self) -> None:
        src = """
        local continue = 1
        local type = "ok"
        local goto = 2
        local function loop_test(items)
            for i = 1, #items do
                if items[i] < 0 then
                    continue
                end
                if items[i] == 99 then
                    goto done
                end
            end
            ::done::
            return continue, type, goto
        end
        """
        res = parse(src)
        out = generate_source(res.chunk)
        self.assertTrue(validate_source(out).valid, out)
        fn = res.chunk.body.statements[3]
        for_stmt = fn.body.body.statements[0]
        if_cont = for_stmt.body.statements[0]
        if_goto = for_stmt.body.statements[1]
        self.assertIsInstance(if_cont.clauses[0].body.statements[0], ContinueStmt)
        self.assertIsInstance(if_goto.clauses[0].body.statements[0], GotoStmt)

    def test_luau_syntax_features(self) -> None:
        src = """
        @native
        local function add<T>(a: number, b: number, ...: T): (number, boolean)
            local c: { [string]: number } = { x = 1 }
            local msg = `sum={a + b}`
            local mode = if a > b then "gt" else "le"
            c.x += (a :: number)
            return c.x, msg ~= mode
        end
        """
        res = parse(src)
        out = generate_source(res.chunk)
        self.assertTrue(validate_source(out).valid, out)
        self.assertIn("luau_attribute", res.dialect_hints)
        self.assertIn("luau_generics", res.dialect_hints)
        self.assertIn("luau_if_expr", res.dialect_hints)
        self.assertIn("luau_interp_string", res.dialect_hints)

    def test_ambiguous_paren_statement_separator(self) -> None:
        src = "local a = f; (a or b)()"
        res = parse(src)
        non_empty = [s for s in res.chunk.body.statements if not isinstance(s, EmptyStmt)]
        self.assertIsInstance(non_empty[0], LocalStmt)
        self.assertIsInstance(non_empty[1], CallStmt)
        out = generate_source(res.chunk)
        self.assertIn("local a = f;\n(a or b)()", out)
        self.assertTrue(validate_source(out).valid, out)

    def test_parenthesized_prefixes_and_unary_exprs_roundtrip(self) -> None:
        src = """
        local i = 1
        local x = -(i + 2)
        local y = ({10, 20})[i]
        local z = (function() return 5 end)()
        return x, y, z
        """
        out = generate_source(parse(src).chunk)
        self.assertIn("-(i + 2)", out)
        self.assertIn("({10, 20})[i]", out)
        self.assertTrue(validate_source(out).valid, out)

    def test_syntax_errors_detected(self) -> None:
        with self.assertRaises(ParserError):
            parse("local x = ")
        with self.assertRaises(ParserError):
            parse("return 1; local y = 2")
        bad_val = validate_source("if true then break end")
        self.assertFalse(bad_val.valid)


if __name__ == "__main__":
    unittest.main()
