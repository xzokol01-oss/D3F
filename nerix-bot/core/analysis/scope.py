"""Lexical scope, variable binding, closure, and upvalue analyzer for Lua/Luau."""

from __future__ import annotations

from dataclasses import dataclass, field

from core.ast.nodes import (
    AssignStmt,
    Block,
    CallExpr,
    Chunk,
    CompoundAssignStmt,
    DoStmt,
    Expr,
    FunctionBody,
    FunctionDeclStmt,
    FunctionExpr,
    GenericForStmt,
    IdentifierExpr,
    IfStmt,
    IndexExpr,
    LocalName,
    LocalStmt,
    MemberExpr,
    MethodCallExpr,
    NodeVisitor,
    NumericForStmt,
    RepeatStmt,
    WhileStmt,
)

ENV_SYMBOLS = frozenset({"_ENV", "_G", "getfenv", "setfenv", "load", "loadstring"})


@dataclass(slots=True)
class VariableSymbol:
    """Metadata for a single lexically scoped local variable or parameter."""

    var_id: int
    name: str
    kind: str  # "local" | "param" | "for_var" | "local_func" | "implicit_self"
    scope_id: int
    function_id: int
    decl_node: LocalName | FunctionDeclStmt | None = None
    init_expr: Expr | None = None
    reads: int = 0
    writes: int = 0
    is_upvalue: bool = False
    upvalue_writes: int = 0
    is_shadowed_later: bool = False

    @property
    def is_immutable(self) -> bool:
        return self.writes == 0 and self.upvalue_writes == 0


@dataclass(slots=True)
class Scope:
    """Lexical block scope."""

    scope_id: int
    parent_id: int | None
    function_id: int
    kind: str
    bindings: dict[str, VariableSymbol] = field(default_factory=dict)


@dataclass(slots=True)
class FunctionInfo:
    """Function boundary and closure/upvalue summary."""

    func_id: int
    parent_func_id: int | None
    name_hint: str
    is_anonymous: bool
    has_vararg: bool
    params: list[VariableSymbol] = field(default_factory=list)
    captured_upvalues: list[VariableSymbol] = field(default_factory=list)
    declared_locals: list[VariableSymbol] = field(default_factory=list)
    global_reads: set[str] = field(default_factory=set)
    global_writes: set[str] = field(default_factory=set)
    env_accesses: set[str] = field(default_factory=set)
    nested_functions: list[int] = field(default_factory=list)


@dataclass(slots=True)
class ScopeAnalysisResult:
    """Complete variable binding, closure, and environment analysis for a Chunk."""

    variables: dict[int, VariableSymbol]
    scopes: dict[int, Scope]
    functions: dict[int, FunctionInfo]
    expr_to_var: dict[int, int]  # id(IdentifierExpr) -> var_id
    decl_to_var: dict[int, int]  # id(LocalName | FunctionDeclStmt) -> var_id
    global_reads: dict[str, int]
    global_writes: dict[str, int]
    env_accesses: set[str]
    shadowed_builtins: set[str]

    def resolve_identifier(self, expr: IdentifierExpr) -> VariableSymbol | None:
        vid = self.expr_to_var.get(id(expr))
        return self.variables.get(vid) if vid is not None else None

    def is_global_unshadowed(self, expr: IdentifierExpr) -> bool:
        return id(expr) not in self.expr_to_var


class ScopeAnalyzer(NodeVisitor):
    """Builds exact Lua/Luau lexical bindings, upvalue flags, and function summaries."""

    def __init__(self) -> None:
        self._next_var_id = 1
        self._next_scope_id = 1
        self._next_func_id = 0

        self.variables: dict[int, VariableSymbol] = {}
        self.scopes: dict[int, Scope] = {}
        self.functions: dict[int, FunctionInfo] = {}
        self.expr_to_var: dict[int, int] = {}
        self.decl_to_var: dict[int, int] = {}
        self.global_reads: dict[str, int] = {}
        self.global_writes: dict[str, int] = {}
        self.env_accesses: set[str] = set()
        self.shadowed_builtins: set[str] = set()

        self._scope_stack: list[Scope] = []
        self._func_stack: list[FunctionInfo] = []

    def analyze(self, chunk: Chunk) -> ScopeAnalysisResult:
        top_func = FunctionInfo(
            func_id=0,
            parent_func_id=None,
            name_hint="<chunk>",
            is_anonymous=False,
            has_vararg=True,
        )
        self.functions[0] = top_func
        self._func_stack.append(top_func)
        self._push_scope("chunk", func_id=0)
        try:
            self.visit(chunk.body)
        finally:
            self._pop_scope()
            self._func_stack.pop()

        return ScopeAnalysisResult(
            variables=self.variables,
            scopes=self.scopes,
            functions=self.functions,
            expr_to_var=self.expr_to_var,
            decl_to_var=self.decl_to_var,
            global_reads=self.global_reads,
            global_writes=self.global_writes,
            env_accesses=self.env_accesses,
            shadowed_builtins=self.shadowed_builtins,
        )

    def _current_scope(self) -> Scope:
        return self._scope_stack[-1]

    def _current_func(self) -> FunctionInfo:
        return self._func_stack[-1]

    def _push_scope(self, kind: str, func_id: int | None = None) -> Scope:
        sid = self._next_scope_id
        self._next_scope_id += 1
        parent_id = self._scope_stack[-1].scope_id if self._scope_stack else None
        fid = self._current_func().func_id if func_id is None else func_id
        scope = Scope(scope_id=sid, parent_id=parent_id, function_id=fid, kind=kind)
        self.scopes[sid] = scope
        self._scope_stack.append(scope)
        return scope

    def _pop_scope(self) -> None:
        self._scope_stack.pop()

    def _declare_var(
        self,
        name: str,
        kind: str,
        decl_node: LocalName | FunctionDeclStmt | None = None,
        init_expr: Expr | None = None,
    ) -> VariableSymbol:
        scope = self._current_scope()
        func = self._current_func()
        if name in scope.bindings:
            scope.bindings[name].is_shadowed_later = True
        else:
            existing = self._lookup(name)
            if existing is not None:
                existing.is_shadowed_later = True

        vid = self._next_var_id
        self._next_var_id += 1
        sym = VariableSymbol(
            var_id=vid,
            name=name,
            kind=kind,
            scope_id=scope.scope_id,
            function_id=func.func_id,
            decl_node=decl_node,
            init_expr=init_expr,
        )
        self.variables[vid] = sym
        scope.bindings[name] = sym
        if decl_node is not None:
            self.decl_to_var[id(decl_node)] = vid
        if kind == "param" or kind == "implicit_self":
            func.params.append(sym)
        else:
            func.declared_locals.append(sym)

        if name in ("string", "table", "math", "bit32", "coroutine", "utf8", "_ENV", "_G"):
            self.shadowed_builtins.add(name)
        return sym

    def _lookup(self, name: str) -> VariableSymbol | None:
        for scope in reversed(self._scope_stack):
            if name in scope.bindings:
                return scope.bindings[name]
        return None

    def _record_read(self, expr: IdentifierExpr) -> None:
        sym = self._lookup(expr.name)
        cur_func = self._current_func()
        if sym is not None:
            self.expr_to_var[id(expr)] = sym.var_id
            sym.reads += 1
            if sym.function_id != cur_func.func_id:
                sym.is_upvalue = True
                if sym not in cur_func.captured_upvalues:
                    cur_func.captured_upvalues.append(sym)
        else:
            self.global_reads[expr.name] = self.global_reads.get(expr.name, 0) + 1
            cur_func.global_reads.add(expr.name)
            if expr.name in ENV_SYMBOLS:
                self.env_accesses.add(expr.name)
                cur_func.env_accesses.add(expr.name)

    def _record_write_target(self, target: Expr, *, is_compound: bool = False) -> None:
        cur_func = self._current_func()
        if isinstance(target, IdentifierExpr):
            sym = self._lookup(target.name)
            if sym is not None:
                self.expr_to_var[id(target)] = sym.var_id
                if is_compound:
                    sym.reads += 1
                sym.writes += 1
                if sym.function_id != cur_func.func_id:
                    sym.is_upvalue = True
                    sym.upvalue_writes += 1
                    if sym not in cur_func.captured_upvalues:
                        cur_func.captured_upvalues.append(sym)
            else:
                if is_compound:
                    self.global_reads[target.name] = self.global_reads.get(target.name, 0) + 1
                    cur_func.global_reads.add(target.name)
                self.global_writes[target.name] = self.global_writes.get(target.name, 0) + 1
                cur_func.global_writes.add(target.name)
                if target.name in ENV_SYMBOLS:
                    self.env_accesses.add(target.name)
                    cur_func.env_accesses.add(target.name)
        elif isinstance(target, IndexExpr):
            self.visit(target.base)
            self.visit(target.index)
        elif isinstance(target, MemberExpr):
            self.visit(target.base)

    # -----------------------------------------------------------------------
    # AST Visitors
    # -----------------------------------------------------------------------

    def visit_IdentifierExpr(self, node: IdentifierExpr) -> None:
        self._record_read(node)

    def visit_LocalStmt(self, node: LocalStmt) -> None:
        # Lua rule: RHS expressions are evaluated BEFORE newly declared locals enter scope
        for val in node.values:
            self.visit(val)
        for idx, local_name in enumerate(node.names):
            # Only bind init_expr when RHS has exact 1-to-1 value (or tail isn't multiret ambiguous)
            init_expr: Expr | None = None
            if idx < len(node.values):
                init_expr = node.values[idx]
                if idx == len(node.values) - 1 and len(node.names) > len(node.values):
                    # Multi-return expansion across remaining names
                    init_expr = None
            self._declare_var(local_name.name, kind="local", decl_node=local_name, init_expr=init_expr)

    def visit_AssignStmt(self, node: AssignStmt) -> None:
        for val in node.values:
            self.visit(val)
        for tgt in node.targets:
            self._record_write_target(tgt, is_compound=False)

    def visit_CompoundAssignStmt(self, node: CompoundAssignStmt) -> None:
        self.visit(node.value)
        self._record_write_target(node.target, is_compound=True)

    def visit_DoStmt(self, node: DoStmt) -> None:
        self._push_scope("do")
        try:
            self.visit(node.body)
        finally:
            self._pop_scope()

    def visit_IfStmt(self, node: IfStmt) -> None:
        for clause in node.clauses:
            self.visit(clause.condition)
            self._push_scope("if_branch")
            try:
                self.visit(clause.body)
            finally:
                self._pop_scope()
        if node.else_body is not None:
            self._push_scope("else")
            try:
                self.visit(node.else_body)
            finally:
                self._pop_scope()

    def visit_WhileStmt(self, node: WhileStmt) -> None:
        self.visit(node.condition)
        self._push_scope("while")
        try:
            self.visit(node.body)
        finally:
            self._pop_scope()

    def visit_RepeatStmt(self, node: RepeatStmt) -> None:
        # Lua rule: variables declared inside repeat body are visible in `until` condition
        self._push_scope("repeat")
        try:
            self.visit(node.body)
            self.visit(node.condition)
        finally:
            self._pop_scope()

    def visit_NumericForStmt(self, node: NumericForStmt) -> None:
        self.visit(node.start)
        self.visit(node.stop)
        if node.step is not None:
            self.visit(node.step)
        self._push_scope("numeric_for")
        try:
            self._declare_var(node.var.name, kind="for_var", decl_node=node.var)
            self.visit(node.body)
        finally:
            self._pop_scope()

    def visit_GenericForStmt(self, node: GenericForStmt) -> None:
        for it in node.iterators:
            self.visit(it)
        self._push_scope("generic_for")
        try:
            for v in node.vars:
                self._declare_var(v.name, kind="for_var", decl_node=v)
            self.visit(node.body)
        finally:
            self._pop_scope()

    def _visit_function(
        self,
        body: FunctionBody,
        *,
        name_hint: str,
        is_anonymous: bool,
        has_implicit_self: bool = False,
    ) -> None:
        self._next_func_id += 1
        fid = self._next_func_id
        parent = self._current_func()
        parent.nested_functions.append(fid)

        finfo = FunctionInfo(
            func_id=fid,
            parent_func_id=parent.func_id,
            name_hint=name_hint,
            is_anonymous=is_anonymous,
            has_vararg=body.has_vararg,
        )
        self.functions[fid] = finfo
        self._func_stack.append(finfo)
        self._push_scope("function", func_id=fid)
        try:
            if has_implicit_self:
                self._declare_var("self", kind="implicit_self")
            for p in body.params:
                self._declare_var(p.name, kind="param", decl_node=p)
            self.visit(body.body)
        finally:
            self._pop_scope()
            self._func_stack.pop()

    def visit_FunctionDeclStmt(self, node: FunctionDeclStmt) -> None:
        if node.is_local:
            # `local function f()` defines f BEFORE visiting body (allows self-recursion)
            self._declare_var(node.name.parts[0], kind="local_func", decl_node=node)
            name_hint = node.name.parts[0]
        else:
            # Non-local `function a.b.c()` writes to `a` (if single part) or reads `a`
            root = node.name.parts[0]
            if len(node.name.parts) == 1 and node.name.method is None:
                self._record_write_target(IdentifierExpr(name=root), is_compound=False)
            else:
                self._record_read(IdentifierExpr(name=root))
            name_hint = ".".join(node.name.parts) + (f":{node.name.method}" if node.name.method else "")

        self._visit_function(
            node.body,
            name_hint=name_hint,
            is_anonymous=False,
            has_implicit_self=(node.name.method is not None),
        )

    def visit_FunctionExpr(self, node: FunctionExpr) -> None:
        self._visit_function(
            node.body,
            name_hint="<anonymous>",
            is_anonymous=True,
            has_implicit_self=False,
        )


def analyze_scopes(chunk: Chunk) -> ScopeAnalysisResult:
    """Analyze lexical scopes, bindings, closures, and upvalues."""
    return ScopeAnalyzer().analyze(chunk)
