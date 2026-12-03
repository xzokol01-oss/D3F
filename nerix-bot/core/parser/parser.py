"""Recursive-descent and Pratt parser supporting Lua (5.1-5.4) and Luau."""

from __future__ import annotations

from dataclasses import dataclass, field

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
    FunctionName,
    GenericForStmt,
    GotoStmt,
    IdentifierExpr,
    IfClause,
    IfExpr,
    IfExprClause,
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
from core.errors import ParserError, SourcePosition, SourceSpan
from core.lexer.lexer import LexResult, Lexer
from core.lexer.tokens import Token, TokenType


@dataclass(slots=True)
class ParseResult:
    """Result of parsing Lua/Luau source."""

    chunk: Chunk
    dialect_hints: set[str] = field(default_factory=set)
    comments: list[Token] = field(default_factory=list)


_BINARY_PRECEDENCE: dict[TokenType, tuple[int, int, str]] = {
    # token -> (left_bp, right_bp, op_symbol)
    TokenType.OR: (1, 2, "or"),
    TokenType.AND: (3, 4, "and"),
    TokenType.LT: (5, 6, "<"),
    TokenType.GT: (5, 6, ">"),
    TokenType.LE: (5, 6, "<="),
    TokenType.GE: (5, 6, ">="),
    TokenType.NEQ: (5, 6, "~="),
    TokenType.EQ: (5, 6, "=="),
    TokenType.PIPE: (7, 8, "|"),
    TokenType.TILDE: (9, 10, "~"),
    TokenType.AMPERSAND: (11, 12, "&"),
    TokenType.SHIFT_LEFT: (13, 14, "<<"),
    TokenType.SHIFT_RIGHT: (13, 14, ">>"),
    TokenType.CONCAT: (16, 15, ".."),  # right-associative
    TokenType.PLUS: (17, 18, "+"),
    TokenType.MINUS: (17, 18, "-"),
    TokenType.STAR: (19, 20, "*"),
    TokenType.SLASH: (19, 20, "/"),
    TokenType.DOUBLE_SLASH: (19, 20, "//"),
    TokenType.PERCENT: (19, 20, "%"),
    TokenType.CARET: (24, 23, "^"),  # right-associative (higher than unary)
}

_UNARY_OPS: dict[TokenType, tuple[int, str]] = {
    TokenType.NOT: (22, "not"),
    TokenType.HASH: (22, "#"),
    TokenType.MINUS: (22, "-"),
    TokenType.TILDE: (22, "~"),
}

_COMPOUND_ASSIGN_OPS: dict[TokenType, str] = {
    TokenType.PLUS_ASSIGN: "+=",
    TokenType.MINUS_ASSIGN: "-=",
    TokenType.STAR_ASSIGN: "*=",
    TokenType.SLASH_ASSIGN: "/=",
    TokenType.DOUBLE_SLASH_ASSIGN: "//=",
    TokenType.PERCENT_ASSIGN: "%=",
    TokenType.CARET_ASSIGN: "^=",
    TokenType.CONCAT_ASSIGN: "..=",
}

_BLOCK_TERMINATORS: set[TokenType] = {
    TokenType.EOF,
    TokenType.END,
    TokenType.ELSE,
    TokenType.ELSEIF,
    TokenType.UNTIL,
}

_ASSIGNABLE_TYPES = (IdentifierExpr, IndexExpr, MemberExpr)


class Parser:
    """Lua (5.1-5.4) and Luau parser."""

    def __init__(self, tokens: list[Token], source: str = "", dialect_hints: set[str] | None = None) -> None:
        self.tokens = tokens
        self.source = source
        self.pos = 0
        self.dialect_hints: set[str] = set(dialect_hints or set())

    def _current(self) -> Token:
        if self.pos < len(self.tokens):
            return self.tokens[self.pos]
        return self.tokens[-1]

    def _peek(self, ahead: int = 1) -> Token:
        idx = self.pos + ahead
        if idx < len(self.tokens):
            return self.tokens[idx]
        return self.tokens[-1]

    def _advance(self) -> Token:
        tok = self._current()
        if self.pos < len(self.tokens) - 1:
            self.pos += 1
        return tok

    def _check(self, tok_type: TokenType) -> bool:
        return self._current().type == tok_type

    def _match(self, tok_type: TokenType) -> Token | None:
        if self._check(tok_type):
            return self._advance()
        return None

    def _snippet(self, pos: SourcePosition) -> str:
        if not self.source:
            return ""
        lines = self.source.splitlines()
        if 1 <= pos.line <= len(lines):
            line = lines[pos.line - 1]
            caret = " " * max(0, pos.column - 1) + "^"
            return f"{line}\n  {caret}"
        return ""

    def _error(self, message: str, token: Token | None = None) -> ParserError:
        tok = token or self._current()
        pos = tok.span.start
        return ParserError(message, position=pos, snippet=self._snippet(pos))

    def _expect(self, tok_type: TokenType, context: str = "") -> Token:
        tok = self._current()
        if tok.type != tok_type:
            suffix = f" {context}" if context else ""
            raise self._error(
                f"Expected {tok_type.name}{suffix}, got {tok.type.name} ({tok.lexeme!r})",
                tok,
            )
        return self._advance()

    @staticmethod
    def _span(start: SourcePosition, end: SourcePosition) -> SourceSpan:
        return SourceSpan(start=start, end=end)

    def parse(self) -> Chunk:
        start_pos = self._current().span.start
        block = self._parse_block(allow_top_level=True)
        eof = self._current()
        if eof.type != TokenType.EOF:
            raise self._error(f"Unexpected token {eof.lexeme!r} after top-level block", eof)
        return Chunk(body=block, span=self._span(start_pos, eof.span.end))

    def _parse_block(self, *, allow_top_level: bool = False) -> Block:
        start_pos = self._current().span.start
        stmts: list[Statement] = []
        while self._current().type not in _BLOCK_TERMINATORS:
            stmt = self._parse_statement()
            stmts.append(stmt)
            if isinstance(stmt, ReturnStmt):
                # Optional trailing semicolon after return
                while self._match(TokenType.SEMICOLON):
                    pass
                if self._current().type not in _BLOCK_TERMINATORS:
                    raise self._error(
                        "Expected block end after 'return' statement",
                        self._current(),
                    )
                break
        end_pos = stmts[-1].span.end if stmts and stmts[-1].span else self._current().span.start
        return Block(statements=stmts, span=self._span(start_pos, end_pos))

    def _is_contextual_continue(self) -> bool:
        tok = self._current()
        if tok.type != TokenType.IDENTIFIER or tok.lexeme != "continue":
            return False
        nxt = self._peek(1)
        if nxt.type in (
            TokenType.ASSIGN,
            TokenType.COMMA,
            TokenType.DOT,
            TokenType.LBRACKET,
            TokenType.COLON,
            TokenType.LPAREN,
            TokenType.LBRACE,
            TokenType.STRING,
            TokenType.LONG_STRING,
            *_COMPOUND_ASSIGN_OPS.keys(),
        ):
            return False
        return True

    def _is_contextual_goto(self) -> bool:
        tok = self._current()
        if tok.type != TokenType.IDENTIFIER or tok.lexeme != "goto":
            return False
        nxt = self._peek(1)
        return nxt.type == TokenType.IDENTIFIER

    def _is_contextual_type_decl(self) -> bool:
        tok = self._current()
        if tok.type != TokenType.IDENTIFIER:
            return False
        if tok.lexeme == "export":
            return (
                self._peek(1).type == TokenType.IDENTIFIER
                and self._peek(1).lexeme == "type"
                and self._peek(2).type == TokenType.IDENTIFIER
            )
        if tok.lexeme == "type":
            if self._peek(1).type != TokenType.IDENTIFIER:
                return False
            after_name = self._peek(2).type
            return after_name in (TokenType.ASSIGN, TokenType.LT)
        return False

    def _parse_statement(self) -> Statement:
        tok = self._current()

        if tok.type == TokenType.SEMICOLON:
            self._advance()
            return EmptyStmt(span=tok.span)

        if tok.type == TokenType.DO:
            return self._parse_do_stmt()

        if tok.type == TokenType.WHILE:
            return self._parse_while_stmt()

        if tok.type == TokenType.REPEAT:
            return self._parse_repeat_stmt()

        if tok.type == TokenType.IF:
            return self._parse_if_stmt()

        if tok.type == TokenType.FOR:
            return self._parse_for_stmt()

        if tok.type == TokenType.FUNCTION:
            return self._parse_function_decl(is_local=False, attributes=[])

        if tok.type == TokenType.LOCAL:
            return self._parse_local_stmt(attributes=[])

        if tok.type == TokenType.RETURN:
            return self._parse_return_stmt()

        if tok.type == TokenType.BREAK:
            self._advance()
            self._match(TokenType.SEMICOLON)
            return BreakStmt(span=tok.span)

        if tok.type == TokenType.DOUBLE_COLON:
            return self._parse_label_stmt()

        if tok.type == TokenType.AT:
            return self._parse_attributed_stmt()

        if self._is_contextual_continue():
            self._advance()
            self.dialect_hints.add("luau_continue")
            self._match(TokenType.SEMICOLON)
            return ContinueStmt(span=tok.span)

        if self._is_contextual_goto():
            self._advance()
            label_tok = self._expect(TokenType.IDENTIFIER, "for goto target label")
            self.dialect_hints.add("lua52_goto")
            return GotoStmt(label=label_tok.lexeme, span=self._span(tok.span.start, label_tok.span.end))

        if self._is_contextual_type_decl():
            return self._parse_type_alias()

        return self._parse_expr_stmt()

    def _parse_do_stmt(self) -> DoStmt:
        start = self._expect(TokenType.DO).span.start
        body = self._parse_block()
        end = self._expect(TokenType.END, "to close 'do' block").span.end
        return DoStmt(body=body, span=self._span(start, end))

    def _parse_while_stmt(self) -> WhileStmt:
        start = self._expect(TokenType.WHILE).span.start
        cond = self._parse_expr()
        self._expect(TokenType.DO, "after 'while' condition")
        body = self._parse_block()
        end = self._expect(TokenType.END, "to close 'while' loop").span.end
        return WhileStmt(condition=cond, body=body, span=self._span(start, end))

    def _parse_repeat_stmt(self) -> RepeatStmt:
        start = self._expect(TokenType.REPEAT).span.start
        body = self._parse_block()
        self._expect(TokenType.UNTIL, "to close 'repeat' loop")
        cond = self._parse_expr()
        end = cond.span.end if cond.span else self._current().span.end
        return RepeatStmt(body=body, condition=cond, span=self._span(start, end))

    def _parse_if_stmt(self) -> IfStmt:
        start = self._expect(TokenType.IF).span.start
        clauses: list[IfClause] = []
        cond = self._parse_expr()
        self._expect(TokenType.THEN, "after 'if' condition")
        body = self._parse_block()
        clauses.append(IfClause(condition=cond, body=body, span=self._span(start, body.span.end if body.span else start)))

        while self._check(TokenType.ELSEIF):
            ei_start = self._advance().span.start
            ei_cond = self._parse_expr()
            self._expect(TokenType.THEN, "after 'elseif' condition")
            ei_body = self._parse_block()
            clauses.append(
                IfClause(
                    condition=ei_cond,
                    body=ei_body,
                    span=self._span(ei_start, ei_body.span.end if ei_body.span else ei_start),
                )
            )

        else_body: Block | None = None
        if self._match(TokenType.ELSE):
            else_body = self._parse_block()

        end = self._expect(TokenType.END, "to close 'if' statement").span.end
        return IfStmt(clauses=clauses, else_body=else_body, span=self._span(start, end))

    def _parse_local_name(self) -> LocalName:
        name_tok = self._expect(TokenType.IDENTIFIER, "variable name")
        type_ann: TypeNode | None = None
        if self._match(TokenType.COLON):
            self.dialect_hints.add("luau_type_annotation")
            type_ann = self._parse_type()
        end = type_ann.span.end if (type_ann and type_ann.span) else name_tok.span.end
        return LocalName(name=name_tok.lexeme, type_annotation=type_ann, span=self._span(name_tok.span.start, end))

    def _parse_for_stmt(self) -> Statement:
        start = self._expect(TokenType.FOR).span.start
        first_var = self._parse_local_name()

        if self._match(TokenType.ASSIGN):
            start_expr = self._parse_expr()
            self._expect(TokenType.COMMA, "in numeric 'for' loop")
            stop_expr = self._parse_expr()
            step_expr: Expr | None = None
            if self._match(TokenType.COMMA):
                step_expr = self._parse_expr()
            self._expect(TokenType.DO, "after 'for' bounds")
            body = self._parse_block()
            end = self._expect(TokenType.END, "to close 'for' loop").span.end
            return NumericForStmt(
                var=first_var,
                start=start_expr,
                stop=stop_expr,
                step=step_expr,
                body=body,
                span=self._span(start, end),
            )

        vars_list = [first_var]
        while self._match(TokenType.COMMA):
            vars_list.append(self._parse_local_name())
        self._expect(TokenType.IN, "in generic 'for' loop")
        iterators = self._parse_expr_list()
        self._expect(TokenType.DO, "after 'for' iterators")
        body = self._parse_block()
        end = self._expect(TokenType.END, "to close 'for' loop").span.end
        return GenericForStmt(
            vars=vars_list,
            iterators=iterators,
            body=body,
            span=self._span(start, end),
        )

    def _parse_attributed_stmt(self) -> Statement:
        self.dialect_hints.add("luau_attribute")
        attrs: list[str] = []
        while self._match(TokenType.AT):
            if self._match(TokenType.LBRACKET):
                # @[attr1, attr2]
                parts: list[str] = []
                while not self._check(TokenType.RBRACKET) and not self._check(TokenType.EOF):
                    parts.append(self._advance().lexeme)
                self._expect(TokenType.RBRACKET, "to close attribute list")
                attrs.append("@[" + " ".join(parts) + "]")
            else:
                name_tok = self._expect(TokenType.IDENTIFIER, "for Luau attribute")
                attrs.append("@" + name_tok.lexeme)

        if self._check(TokenType.FUNCTION):
            return self._parse_function_decl(is_local=False, attributes=attrs)
        if self._check(TokenType.LOCAL):
            return self._parse_local_stmt(attributes=attrs)
        raise self._error("Luau attributes must precede a 'function' or 'local function' declaration")

    def _parse_local_stmt(self, *, attributes: list[str]) -> Statement:
        start = self._expect(TokenType.LOCAL).span.start
        if self._check(TokenType.FUNCTION):
            return self._parse_function_decl(is_local=True, attributes=attributes, start_override=start)
        if attributes:
            raise self._error("Luau attributes can only decorate function declarations")

        names = [self._parse_local_name()]
        while self._match(TokenType.COMMA):
            names.append(self._parse_local_name())

        values: list[Expr] = []
        if self._match(TokenType.ASSIGN):
            values = self._parse_expr_list()

        end = (
            values[-1].span.end
            if values and values[-1].span
            else (names[-1].span.end if names[-1].span else start)
        )
        return LocalStmt(names=names, values=values, span=self._span(start, end))

    def _parse_function_decl(
        self,
        *,
        is_local: bool,
        attributes: list[str],
        start_override: SourcePosition | None = None,
    ) -> FunctionDeclStmt:
        fn_tok = self._expect(TokenType.FUNCTION)
        start = start_override or fn_tok.span.start

        if is_local:
            name_tok = self._expect(TokenType.IDENTIFIER, "after 'local function'")
            fn_name = FunctionName(parts=[name_tok.lexeme], method=None, span=name_tok.span)
        else:
            name_start = self._current().span.start
            parts = [self._expect(TokenType.IDENTIFIER, "function name").lexeme]
            while self._match(TokenType.DOT):
                parts.append(self._expect(TokenType.IDENTIFIER, "member function name").lexeme)
            method: str | None = None
            if self._match(TokenType.COLON):
                method = self._expect(TokenType.IDENTIFIER, "method name").lexeme
            name_end = self.tokens[self.pos - 1].span.end
            fn_name = FunctionName(parts=parts, method=method, span=self._span(name_start, name_end))

        body = self._parse_function_body()
        end = body.span.end if body.span else fn_tok.span.end
        return FunctionDeclStmt(
            name=fn_name,
            body=body,
            is_local=is_local,
            attributes=attributes,
            span=self._span(start, end),
        )

    def _parse_generic_list(self) -> list[str]:
        generics: list[str] = []
        if not self._match(TokenType.LT):
            return generics
        self.dialect_hints.add("luau_generics")
        while not self._check(TokenType.GT) and not self._check(TokenType.EOF):
            tok = self._expect(TokenType.IDENTIFIER, "generic type parameter")
            name = tok.lexeme
            if self._match(TokenType.VARARG):
                name += "..."
            if self._match(TokenType.ASSIGN):
                # Generic default type
                self._parse_type()
            generics.append(name)
            if not self._match(TokenType.COMMA):
                break
        self._expect(TokenType.GT, "to close generic parameter list")
        return generics

    def _parse_function_body(self) -> FunctionBody:
        start = self._current().span.start
        generics = self._parse_generic_list()
        self._expect(TokenType.LPAREN, "to start function parameter list")

        params: list[LocalName] = []
        has_vararg = False
        vararg_type: TypeNode | None = None

        if not self._check(TokenType.RPAREN):
            while True:
                if self._match(TokenType.VARARG):
                    has_vararg = True
                    if self._match(TokenType.COLON):
                        self.dialect_hints.add("luau_type_annotation")
                        vararg_type = self._parse_type()
                    break
                params.append(self._parse_local_name())
                if not self._match(TokenType.COMMA):
                    break

        self._expect(TokenType.RPAREN, "to close function parameter list")

        return_type: TypeNode | None = None
        if self._match(TokenType.COLON):
            self.dialect_hints.add("luau_type_annotation")
            return_type = self._parse_type(allow_pack=True)

        block = self._parse_block()
        end = self._expect(TokenType.END, "to close function body").span.end
        return FunctionBody(
            params=params,
            has_vararg=has_vararg,
            vararg_type=vararg_type,
            return_type=return_type,
            generics=generics,
            body=block,
            span=self._span(start, end),
        )

    def _parse_return_stmt(self) -> ReturnStmt:
        start = self._expect(TokenType.RETURN).span.start
        values: list[Expr] = []
        if self._current().type not in _BLOCK_TERMINATORS and self._current().type != TokenType.SEMICOLON:
            values = self._parse_expr_list()
        end = values[-1].span.end if values and values[-1].span else start
        return ReturnStmt(values=values, span=self._span(start, end))

    def _parse_label_stmt(self) -> LabelStmt:
        start = self._expect(TokenType.DOUBLE_COLON).span.start
        name_tok = self._expect(TokenType.IDENTIFIER, "for label name")
        end = self._expect(TokenType.DOUBLE_COLON, "to close label").span.end
        self.dialect_hints.add("lua52_goto")
        return LabelStmt(name=name_tok.lexeme, span=self._span(start, end))

    def _parse_type_alias(self) -> TypeAliasStmt:
        self.dialect_hints.add("luau_type_alias")
        start = self._current().span.start
        exported = False
        if self._current().lexeme == "export":
            exported = True
            self._advance()
        self._advance()  # 'type'
        name_tok = self._expect(TokenType.IDENTIFIER, "type alias name")
        generics = self._parse_generic_list()
        self._expect(TokenType.ASSIGN, "in type alias declaration")
        type_val = self._parse_type()
        end = type_val.span.end if type_val.span else name_tok.span.end
        return TypeAliasStmt(
            name=name_tok.lexeme,
            generics=generics,
            type_value=type_val,
            exported=exported,
            span=self._span(start, end),
        )

    def _parse_expr_stmt(self) -> Statement:
        first = self._parse_suffixed_expr(allow_non_prefix_call=False)
        start = first.span.start if first.span else self._current().span.start

        if self._current().type in _COMPOUND_ASSIGN_OPS:
            if not isinstance(first, _ASSIGNABLE_TYPES):
                raise self._error("Invalid assignment target for compound assignment", self._current())
            op_tok = self._advance()
            self.dialect_hints.add("luau_compound_assign")
            rhs = self._parse_expr()
            end = rhs.span.end if rhs.span else op_tok.span.end
            return CompoundAssignStmt(
                target=first,
                op=_COMPOUND_ASSIGN_OPS[op_tok.type],
                value=rhs,
                span=self._span(start, end),
            )

        if self._check(TokenType.ASSIGN) or self._check(TokenType.COMMA):
            targets: list[Expr] = [first]
            if not isinstance(first, _ASSIGNABLE_TYPES):
                raise self._error("Syntax error: expression is not assignable")
            while self._match(TokenType.COMMA):
                nxt = self._parse_suffixed_expr(allow_non_prefix_call=False)
                if not isinstance(nxt, _ASSIGNABLE_TYPES):
                    raise self._error("Syntax error: assignment target is not assignable")
                targets.append(nxt)
            self._expect(TokenType.ASSIGN, "in assignment statement")
            values = self._parse_expr_list()
            end = values[-1].span.end if values and values[-1].span else start
            return AssignStmt(targets=targets, values=values, span=self._span(start, end))

        if isinstance(first, (CallExpr, MethodCallExpr)):
            return CallStmt(call=first, span=first.span)

        raise self._error(
            f"Unexpected expression in statement position (expected assignment or call)",
        )

    # -----------------------------------------------------------------------
    # Expressions
    # -----------------------------------------------------------------------

    def _parse_expr_list(self) -> list[Expr]:
        exprs = [self._parse_expr()]
        while self._match(TokenType.COMMA):
            exprs.append(self._parse_expr())
        return exprs

    def _parse_expr(self, min_bp: int = 0) -> Expr:
        tok = self._current()
        if tok.type in _UNARY_OPS:
            un_bp, op = _UNARY_OPS[tok.type]
            self._advance()
            if tok.type == TokenType.TILDE:
                self.dialect_hints.add("lua53_bitwise")
            operand = self._parse_expr(un_bp)
            end = operand.span.end if operand.span else tok.span.end
            lhs: Expr = UnaryExpr(op=op, operand=operand, span=self._span(tok.span.start, end))
        else:
            lhs = self._parse_simple_with_cast()

        while True:
            op_tok = self._current()
            if op_tok.type not in _BINARY_PRECEDENCE:
                break
            l_bp, r_bp, op = _BINARY_PRECEDENCE[op_tok.type]
            if l_bp < min_bp:
                break
            self._advance()
            if op_tok.type in (
                TokenType.AMPERSAND,
                TokenType.PIPE,
                TokenType.TILDE,
                TokenType.SHIFT_LEFT,
                TokenType.SHIFT_RIGHT,
            ):
                self.dialect_hints.add("lua53_bitwise")
            elif op_tok.type == TokenType.DOUBLE_SLASH:
                self.dialect_hints.add("floor_division")
            rhs = self._parse_expr(r_bp)
            l_start = lhs.span.start if lhs.span else op_tok.span.start
            r_end = rhs.span.end if rhs.span else op_tok.span.end
            lhs = BinaryExpr(op=op, left=lhs, right=rhs, span=self._span(l_start, r_end))

        return lhs

    def _parse_simple_with_cast(self) -> Expr:
        expr = self._parse_simple_expr()
        while self._match(TokenType.DOUBLE_COLON):
            self.dialect_hints.add("luau_type_cast")
            t_node = self._parse_type()
            start = expr.span.start if expr.span else self._current().span.start
            end = t_node.span.end if t_node.span else start
            expr = TypeCastExpr(expr=expr, type_annotation=t_node, span=self._span(start, end))
        return expr

    def _parse_simple_expr(self) -> Expr:
        tok = self._current()

        if tok.type == TokenType.NIL:
            self._advance()
            return NilLiteral(span=tok.span)

        if tok.type == TokenType.TRUE:
            self._advance()
            return BooleanLiteral(value=True, span=tok.span)

        if tok.type == TokenType.FALSE:
            self._advance()
            return BooleanLiteral(value=False, span=tok.span)

        if tok.type == TokenType.NUMBER:
            self._advance()
            assert tok.number_value is not None
            return NumberLiteral(
                value=tok.number_value,
                raw=tok.lexeme,
                is_hex=tok.is_hex_number,
                is_bin=tok.is_bin_number,
                span=tok.span,
            )

        if tok.type in (TokenType.STRING, TokenType.LONG_STRING):
            self._advance()
            return StringLiteral(
                raw_bytes=tok.raw_bytes or b"",
                raw_text=tok.lexeme,
                quote_style="long" if tok.type == TokenType.LONG_STRING else "short",
                long_level=tok.long_bracket_level,
                span=tok.span,
            )

        if tok.type == TokenType.INTERP_SIMPLE:
            self._advance()
            return InterpStringExpr(parts=[tok.raw_bytes or b""], expressions=[], span=tok.span)

        if tok.type == TokenType.INTERP_BEGIN:
            return self._parse_interp_string()

        if tok.type == TokenType.VARARG:
            self._advance()
            return VarargExpr(span=tok.span)

        if tok.type == TokenType.LBRACE:
            return self._parse_table_constructor()

        if tok.type == TokenType.FUNCTION:
            start = tok.span.start
            self._advance()
            body = self._parse_function_body()
            end = body.span.end if body.span else tok.span.end
            return FunctionExpr(body=body, span=self._span(start, end))

        if tok.type == TokenType.AT:
            self.dialect_hints.add("luau_attribute")
            start = tok.span.start
            attrs: list[str] = []
            while self._match(TokenType.AT):
                name_tok = self._expect(TokenType.IDENTIFIER, "attribute name")
                attrs.append("@" + name_tok.lexeme)
            self._expect(TokenType.FUNCTION, "after attribute in expression")
            body = self._parse_function_body()
            end = body.span.end if body.span else start
            return FunctionExpr(body=body, attributes=attrs, span=self._span(start, end))

        if tok.type == TokenType.IF:
            return self._parse_if_expr()

        return self._parse_suffixed_expr(allow_non_prefix_call=False)

    def _parse_interp_string(self) -> InterpStringExpr:
        self.dialect_hints.add("luau_interp_string")
        begin_tok = self._expect(TokenType.INTERP_BEGIN)
        parts: list[bytes] = [begin_tok.raw_bytes or b""]
        exprs: list[Expr] = []
        while True:
            exprs.append(self._parse_expr())
            nxt = self._current()
            if nxt.type == TokenType.INTERP_MID:
                self._advance()
                parts.append(nxt.raw_bytes or b"")
                continue
            if nxt.type == TokenType.INTERP_END:
                self._advance()
                parts.append(nxt.raw_bytes or b"")
                return InterpStringExpr(
                    parts=parts,
                    expressions=exprs,
                    span=self._span(begin_tok.span.start, nxt.span.end),
                )
            raise self._error("Expected closing backtick or next interpolation segment", nxt)

    def _parse_if_expr(self) -> IfExpr:
        self.dialect_hints.add("luau_if_expr")
        start = self._expect(TokenType.IF).span.start
        clauses: list[IfExprClause] = []
        cond = self._parse_expr()
        self._expect(TokenType.THEN, "in 'if' expression")
        then_expr = self._parse_expr()
        clauses.append(
            IfExprClause(
                condition=cond,
                expr=then_expr,
                span=self._span(start, then_expr.span.end if then_expr.span else start),
            )
        )
        while self._match(TokenType.ELSEIF):
            ei_start = self.tokens[self.pos - 1].span.start
            ei_cond = self._parse_expr()
            self._expect(TokenType.THEN, "in 'elseif' expression")
            ei_expr = self._parse_expr()
            clauses.append(
                IfExprClause(
                    condition=ei_cond,
                    expr=ei_expr,
                    span=self._span(ei_start, ei_expr.span.end if ei_expr.span else ei_start),
                )
            )
        self._expect(TokenType.ELSE, "in Luau 'if' expression")
        else_expr = self._parse_expr()
        end = else_expr.span.end if else_expr.span else start
        return IfExpr(clauses=clauses, else_expr=else_expr, span=self._span(start, end))

    def _parse_primary_prefix(self) -> Expr:
        tok = self._current()
        if tok.type == TokenType.IDENTIFIER:
            self._advance()
            return IdentifierExpr(name=tok.lexeme, span=tok.span)
        if tok.type == TokenType.LPAREN:
            start = tok.span.start
            self._advance()
            inner = self._parse_expr()
            end = self._expect(TokenType.RPAREN, "to close parenthesized expression").span.end
            return ParenExpr(expr=inner, span=self._span(start, end))
        raise self._error(f"Expected expression, got {tok.type.name} ({tok.lexeme!r})", tok)

    def _parse_suffixed_expr(self, *, allow_non_prefix_call: bool = False) -> Expr:
        expr = self._parse_primary_prefix()
        start = expr.span.start if expr.span else self._current().span.start

        while True:
            tok = self._current()
            if tok.type == TokenType.DOT:
                self._advance()
                member_tok = self._expect(TokenType.IDENTIFIER, "after '.'")
                expr = MemberExpr(
                    base=expr,
                    member=member_tok.lexeme,
                    span=self._span(start, member_tok.span.end),
                )
            elif tok.type == TokenType.LBRACKET:
                self._advance()
                idx_expr = self._parse_expr()
                end = self._expect(TokenType.RBRACKET, "to close index '[...]'").span.end
                expr = IndexExpr(base=expr, index=idx_expr, span=self._span(start, end))
            elif tok.type == TokenType.COLON:
                self._advance()
                method_tok = self._expect(TokenType.IDENTIFIER, "after ':'")
                args, args_end = self._parse_call_args()
                expr = MethodCallExpr(
                    receiver=expr,
                    method=method_tok.lexeme,
                    args=args,
                    span=self._span(start, args_end),
                )
            elif tok.type in (TokenType.LPAREN, TokenType.LBRACE, TokenType.STRING, TokenType.LONG_STRING):
                args, args_end = self._parse_call_args()
                expr = CallExpr(
                    callee=expr,
                    args=args,
                    span=self._span(start, args_end),
                )
            else:
                break

        return expr

    def _parse_call_args(self) -> tuple[list[Expr], SourcePosition]:
        tok = self._current()
        if tok.type == TokenType.LPAREN:
            self._advance()
            args: list[Expr] = []
            if not self._check(TokenType.RPAREN):
                args = self._parse_expr_list()
            end = self._expect(TokenType.RPAREN, "to close call arguments").span.end
            return args, end
        if tok.type == TokenType.LBRACE:
            tbl = self._parse_table_constructor()
            assert tbl.span is not None
            return [tbl], tbl.span.end
        if tok.type in (TokenType.STRING, TokenType.LONG_STRING):
            self._advance()
            lit = StringLiteral(
                raw_bytes=tok.raw_bytes or b"",
                raw_text=tok.lexeme,
                quote_style="long" if tok.type == TokenType.LONG_STRING else "short",
                long_level=tok.long_bracket_level,
                span=tok.span,
            )
            return [lit], tok.span.end
        raise self._error("Expected function call arguments", tok)

    def _parse_table_constructor(self) -> TableConstructorExpr:
        start = self._expect(TokenType.LBRACE).span.start
        fields: list[TableField] = []

        while not self._check(TokenType.RBRACE):
            f_start = self._current().span.start
            if self._match(TokenType.LBRACKET):
                key_expr = self._parse_expr()
                self._expect(TokenType.RBRACKET, "in table field key")
                self._expect(TokenType.ASSIGN, "in table field")
                val_expr = self._parse_expr()
                f_end = val_expr.span.end if val_expr.span else f_start
                fields.append(TableField(key=key_expr, value=val_expr, is_name_key=False, span=self._span(f_start, f_end)))
            elif self._current().type == TokenType.IDENTIFIER and self._peek(1).type == TokenType.ASSIGN:
                key_tok = self._advance()
                self._advance()  # =
                val_expr = self._parse_expr()
                key_lit = StringLiteral(
                    raw_bytes=key_tok.lexeme.encode("utf-8"),
                    raw_text=key_tok.lexeme,
                    span=key_tok.span,
                )
                f_end = val_expr.span.end if val_expr.span else f_start
                fields.append(TableField(key=key_lit, value=val_expr, is_name_key=True, span=self._span(f_start, f_end)))
            else:
                val_expr = self._parse_expr()
                f_end = val_expr.span.end if val_expr.span else f_start
                fields.append(TableField(key=None, value=val_expr, is_name_key=False, span=self._span(f_start, f_end)))

            if not (self._match(TokenType.COMMA) or self._match(TokenType.SEMICOLON)):
                break

        end = self._expect(TokenType.RBRACE, "to close table constructor").span.end
        return TableConstructorExpr(fields=fields, span=self._span(start, end))

    # -----------------------------------------------------------------------
    # Luau Type Parser (preserves exact normalized type text cleanly)
    # -----------------------------------------------------------------------

    def _parse_type(self, *, allow_pack: bool = False) -> TypeNode:
        start_idx = self.pos
        start_pos = self._current().span.start
        self._parse_type_union(allow_pack=allow_pack)
        end_pos = self.tokens[self.pos - 1].span.end if self.pos > start_idx else start_pos
        lexemes = [t.lexeme for t in self.tokens[start_idx : self.pos]]
        text = self._format_type_tokens(lexemes)
        return RawTypeNode(text=text, span=self._span(start_pos, end_pos))

    @staticmethod
    def _format_type_tokens(lexemes: list[str]) -> str:
        # Clean spacing around punctuation while preserving readable type syntax
        if not lexemes:
            return ""
        out: list[str] = []
        no_space_before = {",", ")", "]", "}", ">", ".", ":", "?", "..."}
        no_space_after = {"(", "[", "{", "<", "."}
        for i, tok in enumerate(lexemes):
            if i > 0:
                prev = lexemes[i - 1]
                if tok in no_space_before or prev in no_space_after:
                    pass
                elif prev == "..." and tok == "":
                    pass
                else:
                    out.append(" ")
            out.append(tok)
        return "".join(out)

    def _parse_type_union(self, *, allow_pack: bool = False) -> None:
        self._match(TokenType.PIPE)  # Optional leading '|' in Luau multiline union
        self._parse_type_intersection(allow_pack=allow_pack)
        while self._match(TokenType.PIPE):
            self._parse_type_intersection(allow_pack=False)

    def _parse_type_intersection(self, *, allow_pack: bool = False) -> None:
        self._match(TokenType.AMPERSAND)  # Optional leading '&'
        self._parse_type_prefix(allow_pack=allow_pack)
        while self._match(TokenType.AMPERSAND):
            self._parse_type_prefix(allow_pack=False)

    def _parse_type_prefix(self, *, allow_pack: bool = False) -> None:
        tok = self._current()

        if tok.type == TokenType.NIL:
            self._advance()
            self._match(TokenType.QUESTION)
            return

        if tok.type in (TokenType.TRUE, TokenType.FALSE, TokenType.STRING):
            self._advance()
            self._match(TokenType.QUESTION)
            return

        if tok.type == TokenType.VARARG:
            # Variadic type pack `...T`
            self._advance()
            self._parse_type_prefix(allow_pack=False)
            return

        if tok.type == TokenType.IDENTIFIER and tok.lexeme == "typeof" and self._peek(1).type == TokenType.LPAREN:
            self._advance()
            self._advance()
            self._parse_expr()
            self._expect(TokenType.RPAREN, "to close typeof(...)")
            self._match(TokenType.QUESTION)
            return

        if tok.type == TokenType.LBRACE:
            self._parse_table_type()
            self._match(TokenType.QUESTION)
            return

        if tok.type == TokenType.LT or tok.type == TokenType.LPAREN:
            # Either function type `<T>(...) -> R` or parenthesized type `(T)` or type pack `(A, B)`
            if tok.type == TokenType.LT:
                self._parse_generic_list()
            self._expect(TokenType.LPAREN, "in parenthesized/function type")
            if not self._check(TokenType.RPAREN):
                while True:
                    # Named param `x: Type` or `...: Type` or bare `Type`
                    if (
                        self._current().type == TokenType.IDENTIFIER
                        and self._peek(1).type == TokenType.COLON
                    ):
                        self._advance()
                        self._advance()
                        self._parse_type()
                    elif self._match(TokenType.VARARG):
                        self._parse_type()
                    else:
                        self._parse_type()
                    if not self._match(TokenType.COMMA):
                        break
            self._expect(TokenType.RPAREN, "to close type list")
            if self._match(TokenType.ARROW):
                self._parse_type(allow_pack=True)
            else:
                self._match(TokenType.QUESTION)
            return

        if tok.type == TokenType.IDENTIFIER:
            self._advance()
            while self._match(TokenType.DOT):
                self._expect(TokenType.IDENTIFIER, "in qualified type name")
            if self._match(TokenType.LT):
                if not self._check(TokenType.GT):
                    while True:
                        self._parse_type()
                        if not self._match(TokenType.COMMA):
                            break
                self._expect(TokenType.GT, "to close generic type arguments")
            elif self._match(TokenType.VARARG):
                # Type pack `T...`
                pass
            self._match(TokenType.QUESTION)
            return

        raise self._error(f"Unexpected token {tok.lexeme!r} in type annotation", tok)

    def _parse_table_type(self) -> None:
        self._expect(TokenType.LBRACE)
        while not self._check(TokenType.RBRACE) and not self._check(TokenType.EOF):
            # Optional access modifier `read` / `write` in newer Luau
            if (
                self._current().type == TokenType.IDENTIFIER
                and self._current().lexeme in ("read", "write")
                and self._peek(1).type in (TokenType.IDENTIFIER, TokenType.LBRACKET)
            ):
                self._advance()
            if self._match(TokenType.LBRACKET):
                self._parse_type()
                self._expect(TokenType.RBRACKET, "in table indexer type")
                self._expect(TokenType.COLON, "after table indexer key")
                self._parse_type()
            elif self._current().type == TokenType.IDENTIFIER and self._peek(1).type == TokenType.COLON:
                self._advance()
                self._advance()
                self._parse_type()
            else:
                # Array-like `{ Type }`
                self._parse_type()
            if not (self._match(TokenType.COMMA) or self._match(TokenType.SEMICOLON)):
                break
        self._expect(TokenType.RBRACE, "to close table type")


def parse(source: str) -> ParseResult:
    """Lex and parse Lua/Luau source code into an AST Chunk."""
    lex_result: LexResult = Lexer(source).tokenize()
    parser = Parser(lex_result.tokens, source=source, dialect_hints=lex_result.dialect_hints)
    chunk = parser.parse()
    return ParseResult(
        chunk=chunk,
        dialect_hints=parser.dialect_hints,
        comments=lex_result.comments,
    )
