"""Generic hybrid STK+REG bytecode-to-Lua AST lifter for NerixLua V1."""

from __future__ import annotations

from dataclasses import dataclass, field
import re
from typing import Any

from core.ast.nodes import (
    AssignStmt,
    BinaryExpr,
    Block,
    BooleanLiteral,
    BreakStmt,
    CallExpr,
    CallStmt,
    Chunk,
    DoStmt,
    Expr,
    FunctionBody,
    FunctionExpr,
    GenericForStmt,
    IdentifierExpr,
    IfClause,
    IfStmt,
    IndexExpr,
    LocalName,
    LocalStmt,
    MemberExpr,
    MethodCallExpr,
    NilLiteral,
    NumberLiteral,
    NumericForStmt,
    RepeatStmt,
    ReturnStmt,
    Statement,
    StringLiteral,
    TableConstructorExpr,
    TableField,
    UnaryExpr,
    VarargExpr,
    WhileStmt,
    clone_ast,
)
from deobfuscation.nerix.extractor import DecodedInsn, DecodedProto, ExtractedNerixVM
from deobfuscation.nerix.opcodes import HandlerSpec

_LUA_IDENT_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
_LUA_KEYWORDS = frozenset(
    {
        "and", "break", "do", "else", "elseif", "end", "false", "for",
        "function", "goto", "if", "in", "local", "nil", "not", "or",
        "repeat", "return", "then", "true", "until", "while",
    }
)
_PURE_GLOBAL_BASES = frozenset({"bit32", "bit", "math", "string", "table", "utf8"})
_PURE_GLOBALS = frozenset(
    {"tostring", "tonumber", "type", "typeof", "select", "next", "pairs", "ipairs", "unpack", "rawget", "rawlen", "rawequal"}
)


def _is_ident(name: str) -> bool:
    return bool(_LUA_IDENT_RE.match(name)) and name not in _LUA_KEYWORDS


def _lit_expr(val: Any) -> Expr:
    if val is None:
        return NilLiteral()
    if type(val) is bool:
        return BooleanLiteral(value=val)
    if type(val) is int:
        if val < 0:
            return UnaryExpr(op="-", operand=NumberLiteral(value=-val, raw=str(-val)))
        return NumberLiteral(value=val, raw=str(val))
    if type(val) is float:
        if val < 0:
            return UnaryExpr(op="-", operand=NumberLiteral(value=-val, raw=repr(-val)))
        raw = str(int(val)) if val.is_integer() and abs(val) < 1e15 else repr(val)
        return NumberLiteral(value=val, raw=raw)
    if type(val) is bytes:
        return StringLiteral(raw_bytes=val, quote_style="short")
    if type(val) is str:
        return StringLiteral(raw_bytes=val.encode("utf-8", errors="surrogateescape"), quote_style="short")
    return NilLiteral()


def _table_access(base: Expr, key: Expr) -> Expr:
    if isinstance(key, StringLiteral):
        txt = key.as_utf8_text()
        if txt is not None and _is_ident(txt):
            return MemberExpr(base=base, member=txt)
    return IndexExpr(base=base, index=key)


def _binop_expr(op: str, left: Expr, right: Expr) -> Expr:
    if op in ("band", "bor", "bxor", "lshift", "rshift"):
        return CallExpr(
            callee=MemberExpr(base=IdentifierExpr(name="bit32"), member=op),
            args=[left, right],
        )
    return BinaryExpr(op=op, left=left, right=right)


def _unop_expr(op: str, operand: Expr) -> Expr:
    if op == "bnot":
        return CallExpr(
            callee=MemberExpr(base=IdentifierExpr(name="bit32"), member="bnot"),
            args=[operand],
        )
    return UnaryExpr(op=op, operand=operand)


_WALK_FIELDS: dict[type, tuple[str, ...]] = {}


def _walk(node: Any, *, stop_at_functions: bool = False):
    stack = [node]
    push = stack.append
    pop = stack.pop
    fields_cache = _WALK_FIELDS
    while stack:
        cur = pop()
        yield cur
        if stop_at_functions and isinstance(cur, FunctionBody):
            continue
        if isinstance(cur, list):
            for item in reversed(cur):
                push(item)
            continue
        t = type(cur)
        fields_tuple = fields_cache.get(t)
        if fields_tuple is None:
            if not hasattr(cur, "__dataclass_fields__"):
                continue
            fields_tuple = tuple(f for f in cur.__dataclass_fields__ if f != "span")
            fields_cache[t] = fields_tuple
        for i in range(len(fields_tuple) - 1, -1, -1):
            val = getattr(cur, fields_tuple[i])
            if val is not None:
                push(val)


def _collect_id_names(node: Any) -> set[str]:
    return {n.name for n in _walk(node) if isinstance(n, IdentifierExpr)}


def _collect_free_reads(
    node: Any,
    bound: frozenset[str] = frozenset(),
    *,
    include_target_writes: bool = False,
) -> set[str]:
    """Collect identifier reads (and optional outer writes) excluding locals bound inside `node`."""
    free: set[str] = set()

    def visit_expr(ex: Any, cur_bound: frozenset[str]) -> None:
        if ex is None:
            return
        if isinstance(ex, IdentifierExpr):
            if ex.name not in cur_bound:
                free.add(ex.name)
            return
        if isinstance(ex, FunctionExpr):
            visit_func_body(ex.body, cur_bound)
            return
        if isinstance(ex, FunctionBody):
            visit_func_body(ex, cur_bound)
            return
        if isinstance(ex, TableConstructorExpr):
            for fld in ex.fields:
                if fld.key is not None and not fld.is_name_key:
                    visit_expr(fld.key, cur_bound)
                visit_expr(fld.value, cur_bound)
            return
        if isinstance(ex, MemberExpr):
            visit_expr(ex.base, cur_bound)
            return
        if isinstance(ex, MethodCallExpr):
            visit_expr(ex.receiver, cur_bound)
            for a in ex.args:
                visit_expr(a, cur_bound)
            return
        if isinstance(ex, list):
            for item in ex:
                visit_expr(item, cur_bound)
            return
        if hasattr(ex, "__dataclass_fields__"):
            for fn in ex.__dataclass_fields__:
                if fn == "span":
                    continue
                visit_expr(getattr(ex, fn), cur_bound)

    def visit_func_body(fb: FunctionBody, outer_bound: frozenset[str]) -> None:
        inner_bound = outer_bound | {p.name for p in fb.params}
        visit_block(fb.body.statements, inner_bound)

    def visit_block(stmts: list[Statement], outer_bound: frozenset[str]) -> None:
        cur = set(outer_bound)
        for st in stmts:
            if isinstance(st, LocalStmt):
                for v in st.values:
                    visit_expr(v, frozenset(cur))
                for ln in st.names:
                    cur.add(ln.name)
            elif isinstance(st, AssignStmt):
                for v in st.values:
                    visit_expr(v, frozenset(cur))
                for t in st.targets:
                    if isinstance(t, IdentifierExpr):
                        if include_target_writes and t.name not in cur:
                            free.add(t.name)
                        continue
                    elif isinstance(t, IndexExpr):
                        visit_expr(t.base, frozenset(cur))
                        visit_expr(t.index, frozenset(cur))
                    elif isinstance(t, MemberExpr):
                        visit_expr(t.base, frozenset(cur))
                    else:
                        visit_expr(t, frozenset(cur))
            elif isinstance(st, CallStmt):
                visit_expr(st.call, frozenset(cur))
            elif isinstance(st, ReturnStmt):
                for v in st.values:
                    visit_expr(v, frozenset(cur))
            elif isinstance(st, IfStmt):
                for cl in st.clauses:
                    visit_expr(cl.condition, frozenset(cur))
                    visit_block(cl.body.statements, frozenset(cur))
                if st.else_body is not None:
                    visit_block(st.else_body.statements, frozenset(cur))
            elif isinstance(st, WhileStmt):
                visit_expr(st.condition, frozenset(cur))
                visit_block(st.body.statements, frozenset(cur))
            elif isinstance(st, RepeatStmt):
                visit_block(st.body.statements, frozenset(cur))
                visit_expr(st.condition, frozenset(cur))
            elif isinstance(st, NumericForStmt):
                visit_expr(st.start, frozenset(cur))
                visit_expr(st.stop, frozenset(cur))
                if st.step is not None:
                    visit_expr(st.step, frozenset(cur))
                visit_block(st.body.statements, frozenset(cur | {st.var.name}))
            elif isinstance(st, GenericForStmt):
                for it in st.iterators:
                    visit_expr(it, frozenset(cur))
                visit_block(st.body.statements, frozenset(cur | {v.name for v in st.vars}))
            elif isinstance(st, DoStmt):
                visit_block(st.body.statements, frozenset(cur))

    if isinstance(node, list):
        visit_block(node, bound)
    elif isinstance(node, Block):
        visit_block(node.statements, bound)
    elif isinstance(node, Statement):
        visit_block([node], bound)
    elif isinstance(node, FunctionBody):
        visit_func_body(node, bound)
    else:
        visit_expr(node, bound)
    return free


def _is_pure_literal_or_ident(expr: Expr) -> bool:
    return isinstance(expr, (NilLiteral, BooleanLiteral, NumberLiteral, StringLiteral, IdentifierExpr, VarargExpr))


def _expr_has_call(expr: Expr) -> bool:
    return any(isinstance(n, (CallExpr, MethodCallExpr)) for n in _walk(expr))


@dataclass
class _TableVal:
    """In-construction table value before it is named or escapes."""

    fields: list[TableField] = field(default_factory=list)
    escaped_expr: Expr | None = None

    def to_expr(self) -> Expr:
        if self.escaped_expr is not None:
            return clone_ast(self.escaped_expr)
        return TableConstructorExpr(fields=[clone_ast(f) for f in self.fields])


@dataclass
class _MethodTarget:
    """Intermediate value pushed by `SELF_K` holding `(obj_expr, method_name)`."""

    obj_expr: Expr
    method: str


@dataclass
class _MultiRetSlot:
    """Placeholder referring to return slot `index` (1-based) of an expanded call."""

    expr: Expr
    slot_idx: int = 1
    source_call_id: int = 0


@dataclass
class _BoxedVarRef:
    """Tracks a reference to an upvalue or local cell captured into a closure."""

    kind: str  # "local" | "upval"
    slot: int
    var_name: str


@dataclass
class _Val:
    """Symbolic expression/value inside VM registers or operand stack."""

    expr: Expr
    table: _TableVal | None = None
    method_target: _MethodTarget | None = None
    mret_slot: _MultiRetSlot | None = None
    box_ref: _BoxedVarRef | None = None
    is_pure: bool = True

    def materialize(self) -> Expr:
        if self.table is not None:
            return self.table.to_expr()
        if self.method_target is not None:
            return _table_access(self.method_target.obj_expr, _lit_expr(self.method_target.method))
        return clone_ast(self.expr)


@dataclass
class _PendingMRet:
    """Latest multi-return producer (`CALL`, `VARARG`, or truncated `PACK_MVAR`)."""

    call_id: int
    expr: Expr
    fixed_prefix: list[Expr] = field(default_factory=list)
    consumed: bool = False
    is_vararg: bool = False


class _VMState:
    """Mutable symbolic VM stack/register state within a basic block."""

    def __init__(self, parent: _ProtoLifter) -> None:
        self.parent = parent
        self.stack: list[_Val] = []
        self.regs: dict[int, _Val] = {}
        self.mret: _PendingMRet | None = None

    def clone(self) -> _VMState:
        st = _VMState(self.parent)
        st.stack = list(self.stack)
        st.regs = dict(self.regs)
        st.mret = self.mret
        return st

    def push(self, val: _Val) -> None:
        self.stack.append(val)

    def pop(self) -> _Val:
        if self.stack:
            return self.stack.pop()
        return _Val(expr=NilLiteral())

    def peek(self, offset: int = 0) -> _Val:
        idx = len(self.stack) - 1 - offset
        if 0 <= idx < len(self.stack):
            return self.stack[idx]
        return _Val(expr=NilLiteral())

    def get_reg(self, r: int) -> _Val:
        v = self.regs.get(r)
        if v is None:
            return _Val(expr=NilLiteral())
        return v

    def set_reg(self, r: int, v: _Val) -> None:
        self.regs[r] = v


@dataclass
class _StructuredRegion:
    stmts: list[Statement]
    next_ki: int | None
    out_state: _VMState | None = None


class _ProtoLifter:
    """Lifts a single DecodedProto into a Lua FunctionBody."""

    def __init__(
        self,
        vm_data: ExtractedNerixVM,
        proto: DecodedProto,
        upval_names: list[str],
        cache: dict[tuple[int, tuple[str, ...]], FunctionBody],
    ) -> None:
        self.vm_data = vm_data
        self.proto = proto
        self.upval_names = upval_names
        self._upval_set = frozenset(upval_names)
        self.cache = cache
        self.insns = proto.insns
        self.by_ki: dict[int, DecodedInsn] = {ins.ki: ins for ins in self.insns}
        self.n_insns = len(self.insns)

        self.local_names: dict[int, str] = {}
        self.declared_locals: set[int] = set()
        self.for_loop_vars: set[int] = set()
        self.temp_counter = 0
        self.call_counter = 0

        self.params: list[LocalName] = []
        for idx in range(1, proto.nparams + 1):
            pname = f"p{idx}"
            while pname in self._upval_set:
                pname = f"l{pname}"
            self.local_names[idx] = pname
            self.declared_locals.add(idx)
            self.params.append(LocalName(name=pname))

        # Reserve upvalue names so child locals don't shadow them.
        # Without this, a child closure with local idx 12 would be named "v12"
        # colliding with an upvalue also named "v12" from parent.
        self._reserved_names: set[str] = set(upval_names) | {p.name for p in self.params}
        # Track which local indices had to be renamed due to collision
        self._renamed_locals: dict[int, str] = {}

        self._scan_locals_and_loops()

    def _local_name(self, idx: int) -> str:
        name = self.local_names.get(idx)
        if name is None:
            base = f"v{idx}"
            name = base
            assigned = set(self.local_names.values()) | self._reserved_names
            while name in assigned:
                name = f"l{name}"
            if name != base:
                self._renamed_locals[idx] = name
            self.local_names[idx] = name
        return name

    def _new_temp(self, prefix: str = "_t") -> str:
        self.temp_counter += 1
        return f"{prefix}{self.temp_counter}"

    def _new_call_id(self) -> int:
        self.call_counter += 1
        return self.call_counter

    def _scan_locals_and_loops(self) -> None:
        self.num_for_headers: dict[int, tuple[int, int, int, int]] = {}
        self.gen_for_headers: dict[int, tuple[int, int, int, int]] = {}
        self.branch_targets: set[int] = set()

        for ins in self.insns:
            k = ins.spec.kind
            if ins.jump_target is not None:
                self.branch_targets.add(ins.jump_target)
            if ins.alt_jump_target is not None:
                self.branch_targets.add(ins.alt_jump_target)

            if k in ("FORPREP_STK_BOX", "FORPREP_REG_BOX"):
                loc_a = ins.a
                self.for_loop_vars.update((loc_a, loc_a + 1, loc_a + 2, loc_a + 3))
                check_ki = None
                for j in range(ins.ki + 1, min(self.n_insns + 1, ins.ki + 8)):
                    cand = self.by_ki.get(j)
                    if cand and cand.spec.kind == "FORCHECK" and cand.a == loc_a:
                        check_ki = j
                        break
                if check_ki is not None:
                    exit_ki = self.by_ki[check_ki].jump_target or (check_ki + 1)
                    step_ki = None
                    for j in range(exit_ki - 1, check_ki, -1):
                        cand = self.by_ki.get(j)
                        if cand and cand.spec.kind == "FORSTEP" and cand.a == loc_a:
                            step_ki = j
                            break
                    if step_ki is not None:
                        self.num_for_headers[ins.ki] = (loc_a, check_ki, step_ki, exit_ki)

            elif k in ("TFORPREP_STK", "TFORPREP_REG"):
                loc_a = ins.a
                loop_ki = None
                for j in range(ins.ki + 1, min(self.n_insns + 1, ins.ki + 8)):
                    cand = self.by_ki.get(j)
                    if cand and cand.spec.kind == "TFORLOOP" and cand.a == loc_a:
                        loop_ki = j
                        break
                if loop_ki is not None:
                    tfor = self.by_ki[loop_ki]
                    nvars = max(1, tfor.c)
                    exit_ki = tfor.jump_target or (loop_ki + 1)
                    for off in range(0, 3 + nvars):
                        self.for_loop_vars.add(loc_a + off)
                    self.gen_for_headers[ins.ki] = (loc_a, loop_ki, nvars, exit_ki)

    def lift(self) -> FunctionBody:
        if self.n_insns == 0:
            return FunctionBody(params=self.params, has_vararg=self.proto.is_vararg, body=Block())

        init_state = _VMState(self)
        region = self._lift_linear_or_cfg(1, set(), None, init_state, allow_inline_decl=True)
        stmts = self._ensure_valid_local_decls(list(region.stmts))
        stmts = _prune_unreachable_after_return(stmts)

        return FunctionBody(
            params=self.params,
            has_vararg=self.proto.is_vararg,
            body=Block(statements=stmts),
        )

    def _ensure_valid_local_decls(self, stmts: list[Statement]) -> list[Statement]:
        param_set = {p.name for p in self.params}
        all_local_names = {self._local_name(idx) for idx in self.local_names} - param_set
        need_hoist: set[str] = set()

        def check_expr(ex: Expr, scope_vars: set[str]) -> None:
            for n in _walk(ex):
                if isinstance(n, FunctionExpr):
                    for inner_name in _collect_free_reads(n.body):
                        if inner_name in all_local_names and inner_name not in scope_vars:
                            need_hoist.add(inner_name)
                elif isinstance(n, IdentifierExpr) and n.name in all_local_names and n.name not in scope_vars:
                    need_hoist.add(n.name)

        def check_block(b: list[Statement], scope_vars: set[str]) -> None:
            cur = set(scope_vars)
            for st in b:
                if isinstance(st, LocalStmt):
                    for v in st.values:
                        check_expr(v, cur)
                    for ln in st.names:
                        cur.add(ln.name)
                elif isinstance(st, AssignStmt):
                    for v in st.values:
                        check_expr(v, cur)
                    for t in st.targets:
                        if isinstance(t, IdentifierExpr):
                            if t.name in all_local_names and t.name not in cur:
                                need_hoist.add(t.name)
                        else:
                            check_expr(t, cur)
                elif isinstance(st, CallStmt):
                    check_expr(st.call, cur)
                elif isinstance(st, ReturnStmt):
                    for v in st.values:
                        check_expr(v, cur)
                elif isinstance(st, IfStmt):
                    for cl in st.clauses:
                        check_expr(cl.condition, cur)
                        check_block(cl.body.statements, cur)
                    if st.else_body is not None:
                        check_block(st.else_body.statements, cur)
                elif isinstance(st, WhileStmt):
                    check_expr(st.condition, cur)
                    check_block(st.body.statements, cur)
                elif isinstance(st, RepeatStmt):
                    check_block(st.body.statements, cur)
                    check_expr(st.condition, cur)
                elif isinstance(st, NumericForStmt):
                    check_expr(st.start, cur)
                    check_expr(st.stop, cur)
                    if st.step is not None:
                        check_expr(st.step, cur)
                    check_block(st.body.statements, cur | {st.var.name})
                elif isinstance(st, GenericForStmt):
                    for it in st.iterators:
                        check_expr(it, cur)
                    check_block(st.body.statements, cur | {v.name for v in st.vars})
                elif isinstance(st, DoStmt):
                    check_block(st.body.statements, cur)

        check_block(stmts, set(param_set))
        if not need_hoist:
            return stmts

        def rewrite_shadowed(b: list[Statement]) -> list[Statement]:
            out: list[Statement] = []
            for st in b:
                if isinstance(st, LocalStmt) and len(st.names) == 1 and st.names[0].name in need_hoist:
                    if st.values:
                        out.append(AssignStmt(targets=[IdentifierExpr(name=st.names[0].name)], values=st.values))
                    continue
                if isinstance(st, IfStmt):
                    for cl in st.clauses:
                        cl.body.statements = rewrite_shadowed(cl.body.statements)
                    if st.else_body is not None:
                        st.else_body.statements = rewrite_shadowed(st.else_body.statements)
                elif isinstance(st, (WhileStmt, RepeatStmt, DoStmt, NumericForStmt, GenericForStmt)):
                    st.body.statements = rewrite_shadowed(st.body.statements)
                out.append(st)
            return out

        stmts = rewrite_shadowed(stmts)
        ordered_hoist = sorted(need_hoist, key=lambda s: (len(s), s))
        if ordered_hoist:
            stmts.insert(0, LocalStmt(names=[LocalName(name=n) for n in ordered_hoist], values=[]))
        return stmts

    def _flush_mret_stmt(self, st: _VMState, emit: list[Statement]) -> None:
        if st.mret is not None and not st.mret.consumed:
            ex = st.mret.expr
            if isinstance(ex, (CallExpr, MethodCallExpr)):
                emit.append(CallStmt(call=clone_ast(ex)))
            st.mret.consumed = True
            st.mret = None

    def _snapshot_side_effect_guard(
        self,
        st: _VMState,
        mutated_name: str | None,
        emit: list[Statement],
        *,
        skip_reg: int | None = None,
    ) -> None:
        def depends_on(v: _Val) -> bool:
            if mutated_name is None:
                # Only snapshot call-results that are not pure (pure calls like
                # tostring/math.* can be recomputed safely; snapshotting them
                # would create noisy temps _tN for every string concat).
                # For impure calls (Instance.new, UDim2.new, etc. not in pure bases)
                # we must snapshot to avoid duplicating the call.
                if v.table is not None:
                    return True
                if _expr_has_call(v.expr):
                    return not _is_pure_expr(v.expr)
                return False
            names = _collect_free_reads(v.expr, include_target_writes=True)
            if mutated_name in names:
                return True
            if v.table is not None:
                for tf in v.table.fields:
                    if mutated_name in _collect_free_reads(tf.value, include_target_writes=True) or (
                        tf.key and mutated_name in _collect_free_reads(tf.key, include_target_writes=True)
                    ):
                        return True
            return False

        for i, val in enumerate(st.stack):
            if val.table is None and not _is_pure_literal_or_ident(val.expr) and depends_on(val):
                tname = self._new_temp()
                emit.append(LocalStmt(names=[LocalName(name=tname)], values=[val.materialize()]))
                st.stack[i] = _Val(expr=IdentifierExpr(name=tname), is_pure=True)
        for r, val in list(st.regs.items()):
            if r == skip_reg:
                continue
            if val.table is None and not _is_pure_literal_or_ident(val.expr) and depends_on(val):
                tname = self._new_temp()
                emit.append(LocalStmt(names=[LocalName(name=tname)], values=[val.materialize()]))
                st.regs[r] = _Val(expr=IdentifierExpr(name=tname), is_pure=True)

    def _emit_local_write(
        self,
        loc_idx: int,
        val_expr: Expr,
        emit: list[Statement],
        st: _VMState,
        *,
        allow_inline_decl: bool,
        skip_reg: int | None = None,
    ) -> None:
        name = self._local_name(loc_idx)
        self._snapshot_side_effect_guard(st, name, emit, skip_reg=skip_reg)
        if allow_inline_decl and loc_idx not in self.declared_locals:
            self.declared_locals.add(loc_idx)
            emit.append(LocalStmt(names=[LocalName(name=name)], values=[clone_ast(val_expr)]))
        else:
            self.declared_locals.add(loc_idx)
            emit.append(AssignStmt(targets=[IdentifierExpr(name=name)], values=[clone_ast(val_expr)]))

    def _lift_child_closure(self, child_pi: int, upval_refs: list[_Val]) -> FunctionExpr:
        up_names: list[str] = []
        for uv in upval_refs:
            if uv.box_ref is not None:
                up_names.append(uv.box_ref.var_name)
            elif isinstance(uv.expr, IdentifierExpr):
                up_names.append(uv.expr.name)
            else:
                up_names.append(f"_upv{len(up_names) + 1}")

        key = (child_pi, tuple(up_names))
        if key not in self.cache:
            child_proto = self.vm_data.protos[child_pi - 1]
            sub = _ProtoLifter(self.vm_data, child_proto, up_names, self.cache)
            self.cache[key] = sub.lift()
        return FunctionExpr(body=clone_ast(self.cache[key]))

    def _exec_op(
        self,
        spec: HandlerSpec,
        insn: DecodedInsn,
        st: _VMState,
        emit: list[Statement],
        *,
        allow_inline_decl: bool,
    ) -> None:
        kind = spec.kind
        a, b, c = insn.a, insn.b, insn.c

        if kind in ("NOP", "DECRYPT_TAIL"):
            return

        if spec.sub_ops:
            for sub in spec.sub_ops:
                self._exec_op(sub, insn, st, emit, allow_inline_decl=allow_inline_decl)
            return

        if kind == "STK_LOADK":
            st.push(_Val(expr=_lit_expr(insn.const_val)))
            return
        if kind == "REG_LOADK":
            st.set_reg(insn.slot(spec.dst_slot or 3), _Val(expr=_lit_expr(insn.const_val)))
            return
        if kind == "STK_LOADNIL":
            st.push(_Val(expr=NilLiteral()))
            return
        if kind == "REG_LOADNIL":
            st.set_reg(insn.slot(spec.dst_slot or 2), _Val(expr=NilLiteral()))
            return
        if kind == "STK_LOADBOOL":
            st.push(_Val(expr=BooleanLiteral(value=bool(spec.bool_val))))
            return
        if kind == "REG_LOADBOOL":
            st.set_reg(insn.slot(spec.dst_slot or 2), _Val(expr=BooleanLiteral(value=bool(spec.bool_val))))
            return

        if kind == "STK_NEWTABLE":
            st.push(_Val(expr=TableConstructorExpr(), table=_TableVal()))
            return
        if kind == "REG_NEWTABLE":
            st.set_reg(insn.slot(spec.dst_slot or 2), _Val(expr=TableConstructorExpr(), table=_TableVal()))
            return
        if kind == "STK_GETTABLE":
            kval = st.pop()
            tval = st.pop()
            if tval.table is not None:
                tname = self._new_temp()
                emit.append(LocalStmt(names=[LocalName(name=tname)], values=[tval.table.to_expr()]))
                texpr: Expr = IdentifierExpr(name=tname)
                tval.table.escaped_expr = texpr
            else:
                texpr = tval.materialize()
            st.push(_Val(expr=_table_access(texpr, kval.materialize()), is_pure=False))
            return
        if kind == "REG_GETTABLE":
            dst_reg = insn.slot(spec.dst_slot or 2)
            tval = st.get_reg(insn.slot(spec.left_slot or 3))
            kval = st.get_reg(insn.slot(spec.right_slot or 4))
            if tval.table is not None:
                tname = self._new_temp()
                emit.append(LocalStmt(names=[LocalName(name=tname)], values=[tval.table.to_expr()]))
                texpr = IdentifierExpr(name=tname)
                tval.table.escaped_expr = texpr
            else:
                texpr = tval.materialize()
            st.set_reg(dst_reg, _Val(expr=_table_access(texpr, kval.materialize()), is_pure=False))
            return
        if kind in ("STK_SETTABLE_POP", "STK_SETTABLE_POP_VK", "STK_SETTABLE_KEEP"):
            if kind == "STK_SETTABLE_POP_VK":
                kval = st.pop()
                tval = st.pop()
                vval = st.pop()
            elif kind == "STK_SETTABLE_KEEP":
                vval = st.pop()
                kval = st.pop()
                tval = st.peek()
            else:
                vval = st.pop()
                kval = st.pop()
                tval = st.pop()

            # Table-construction fast path: direct field append, no side-effect emit
            if tval.table is not None and tval.table.escaped_expr is None:
                kexpr = kval.materialize()
                vexpr = vval.materialize()
                if isinstance(kexpr, StringLiteral):
                    txt = kexpr.as_utf8_text()
                    if txt is not None and _is_ident(txt):
                        tval.table.fields.append(TableField(key=clone_ast(kexpr), value=vexpr, is_name_key=True))
                        return
                tval.table.fields.append(TableField(key=kexpr, value=vexpr, is_name_key=False))
                return
            # For property/mutation SETTABLE, flush and snapshot BEFORE materializing
            # so that any call-result temps are snapshotted and the AssignStmt reuses
            # the temp identifier instead of duplicating the CallExpr.
            self._flush_mret_stmt(st, emit)
            self._snapshot_side_effect_guard(st, None, emit)
            # Popped vals (kval/vval/tval) are not in st.stack, so snapshot above
            # didn't capture them. If any of them directly holds a CallExpr, we
            # must snapshot it explicitly to avoid duplicating the call (e.g.
            #   local _t1 = UDim2.new(...); v7[v8] = UDim2.new(...)  vs  v7[v8] = _t1).
            for _kind in ("_v",):
                if vval.table is None and _expr_has_call(vval.expr) and not _is_pure_expr(vval.expr):
                    tname = self._new_temp()
                    emit.append(LocalStmt(names=[LocalName(name=tname)], values=[clone_ast(vval.expr)]))
                    vval = _Val(expr=IdentifierExpr(name=tname), is_pure=True)
                if kval.table is None and _expr_has_call(kval.expr) and not _is_pure_expr(kval.expr):
                    tname = self._new_temp()
                    emit.append(LocalStmt(names=[LocalName(name=tname)], values=[clone_ast(kval.expr)]))
                    kval = _Val(expr=IdentifierExpr(name=tname), is_pure=True)
                if tval.table is None and _expr_has_call(tval.expr) and not _is_pure_expr(tval.expr):
                    tname = self._new_temp()
                    emit.append(LocalStmt(names=[LocalName(name=tname)], values=[clone_ast(tval.expr)]))
                    tval = _Val(expr=IdentifierExpr(name=tname), is_pure=True)
                break
            kexpr = kval.materialize()
            vexpr = vval.materialize()
            texpr = tval.materialize()
            emit.append(AssignStmt(targets=[_table_access(texpr, kexpr)], values=[vexpr]))
            return
        if kind == "REG_SETTABLE":
            t_reg = insn.slot(spec.dst_slot or 2)
            k_reg = insn.slot(spec.left_slot or 3)
            v_reg = insn.slot(spec.right_slot or 4)
            tval = st.get_reg(t_reg)
            kval = st.get_reg(k_reg)
            vval = st.get_reg(v_reg)
            if tval.table is not None and tval.table.escaped_expr is None:
                kexpr = kval.materialize()
                vexpr = vval.materialize()
                if isinstance(kexpr, StringLiteral):
                    txt = kexpr.as_utf8_text()
                    if txt is not None and _is_ident(txt):
                        tval.table.fields.append(TableField(key=clone_ast(kexpr), value=vexpr, is_name_key=True))
                        return
                tval.table.fields.append(TableField(key=kexpr, value=vexpr, is_name_key=False))
                return
            self._flush_mret_stmt(st, emit)
            self._snapshot_side_effect_guard(st, None, emit)
            # Snapshot replaces st.regs entries, not the previously fetched _Val
            # objects. Re-fetch so that a call-result value that was snapshotted
            # into a temp (e.g. _t1 = UDim2.new(...)) is reused as IdentifierExpr(_t1)
            # instead of duplicating the CallExpr.
            tval = st.get_reg(t_reg)
            kval = st.get_reg(k_reg)
            vval = st.get_reg(v_reg)
            # Also snapshot any of tval/kval/vval themselves if they directly hold
            # a call (popped-stack case analogue for regs). This handles cases where
            # the value to be stored is a call result that would otherwise be
            # emitted twice (once as local _tN, once as duplicated call in SETTABLE).
            def _ensure_not_duplicated(val: _Val, emit: list[Statement]) -> _Val:
                if val.table is None and _expr_has_call(val.expr):
                    # If this exact CallExpr was already snapshotted into a temp
                    # via _snapshot_side_effect_guard, that temp is in st.regs
                    # under some register. Try to find it by scanning emitted temps
                    # for an identical CallExpr; otherwise create a new temp.
                    # For determinism we always create a fresh temp here if needed.
                    for stt in emit[::-1]:
                        if isinstance(stt, LocalStmt) and len(stt.names) == 1 and len(stt.values) == 1:
                            if str(stt.values[0]) == str(val.expr):
                                return _Val(expr=IdentifierExpr(name=stt.names[0].name), is_pure=True)
                    tname = self._new_temp()
                    emit.append(LocalStmt(names=[LocalName(name=tname)], values=[clone_ast(val.expr)]))
                    return _Val(expr=IdentifierExpr(name=tname), is_pure=True)
                return val
            # For REG_SETTABLE the regs themselves were already snapshotted above,
            # but the _Val objects captured before snapshot still hold the old CallExpr.
            # Re-fetch got the new IdentifierExpr if snapshotted, otherwise we may
            # still need to avoid duplication when the call was in the same reg
            # that is being stored (rare, but handled above).
            texpr = tval.materialize()
            kexpr = kval.materialize()
            vexpr = vval.materialize()
            emit.append(AssignStmt(targets=[_table_access(texpr, kexpr)], values=[vexpr]))
            return
        if kind == "STK_SETLIST":
            vals = [st.pop().materialize() for _ in range(a)][::-1]
            tval = st.peek()
            if tval.table is not None and tval.table.escaped_expr is None:
                for ve in vals:
                    tval.table.fields.append(TableField(key=None, value=ve))
                return
            texpr = tval.materialize()
            for idx, ve in enumerate(vals, start=1):
                emit.append(AssignStmt(targets=[IndexExpr(base=clone_ast(texpr), index=_lit_expr(idx))], values=[ve]))
            return
        if kind == "REG_SETLIST":
            tval = st.get_reg(a)
            vals = [st.get_reg(a + i).materialize() for i in range(1, c + 1)]
            if tval.table is not None and tval.table.escaped_expr is None:
                for ve in vals:
                    tval.table.fields.append(TableField(key=None, value=ve))
                return
            texpr = tval.materialize()
            for idx, ve in enumerate(vals, start=1):
                emit.append(AssignStmt(targets=[IndexExpr(base=clone_ast(texpr), index=_lit_expr(idx))], values=[ve]))
            return
        if kind in ("STK_SETLIST_VAR", "REG_SETLIST_VAR"):
            tval = st.peek() if kind == "STK_SETLIST_VAR" else st.get_reg(a)
            if st.mret is not None:
                tail_exprs = list(st.mret.fixed_prefix) + [st.mret.expr]
                st.mret.consumed = True
                st.mret = None
                if tval.table is not None and tval.table.escaped_expr is None:
                    for ve in tail_exprs:
                        tval.table.fields.append(TableField(key=None, value=clone_ast(ve)))
                    return
                for ve in tail_exprs:
                    texpr = tval.materialize()
                    emit.append(
                        AssignStmt(
                            targets=[IndexExpr(base=clone_ast(texpr), index=BinaryExpr("+", UnaryExpr("#", clone_ast(texpr)), _lit_expr(1)))],
                            values=[clone_ast(ve)],
                        )
                    )
            return

        if kind == "STK_GETGLOBAL":
            gname = str(insn.const_val)
            st.push(_Val(expr=IdentifierExpr(name=gname), is_pure=(gname in _PURE_GLOBAL_BASES or gname in _PURE_GLOBALS)))
            return
        if kind == "REG_GETGLOBAL":
            gname = str(insn.const_val)
            st.set_reg(insn.slot(spec.dst_slot or 3), _Val(expr=IdentifierExpr(name=gname), is_pure=(gname in _PURE_GLOBAL_BASES or gname in _PURE_GLOBALS)))
            return
        if kind in ("STK_SETGLOBAL", "REG_SETGLOBAL"):
            self._flush_mret_stmt(st, emit)
            val = st.pop() if kind == "STK_SETGLOBAL" else st.get_reg(insn.slot(spec.src_slot or 3))
            gname = str(insn.const_val)
            self._snapshot_side_effect_guard(st, gname, emit)
            emit.append(AssignStmt(targets=[IdentifierExpr(name=gname)], values=[val.materialize()]))
            return

        if kind == "STK_NEW_EMPTY_LOCAL":
            loc_idx = insn.slot(spec.dst_slot or 2)
            loc_name = self._local_name(loc_idx)
            if loc_idx not in self.declared_locals:
                self.declared_locals.add(loc_idx)
                emit.append(LocalStmt(names=[LocalName(name=loc_name)], values=[]))
            return
        if kind == "STK_BOX_LOCAL":
            return
        if kind == "STK_GETLOCAL":
            lname = self._local_name(a)
            st.push(_Val(expr=IdentifierExpr(name=lname), box_ref=_BoxedVarRef("local", a, lname)))
            return
        if kind == "REG_GETLOCAL":
            loc_idx = insn.slot(spec.src_slot or 2)
            dst_reg = insn.slot(spec.dst_slot or 3)
            lname = self._local_name(loc_idx)
            st.set_reg(dst_reg, _Val(expr=IdentifierExpr(name=lname), box_ref=_BoxedVarRef("local", loc_idx, lname)))
            return
        if kind == "STK_GETLOCAL_BOX":
            lname = self._local_name(a)
            st.push(_Val(expr=IdentifierExpr(name=lname)))
            return
        if kind == "REG_GETLOCAL_BOX":
            loc_idx = insn.slot(spec.src_slot or 2)
            dst_reg = insn.slot(spec.dst_slot or 3)
            lname = self._local_name(loc_idx)
            st.set_reg(dst_reg, _Val(expr=IdentifierExpr(name=lname)))
            return
        if kind in ("STK_SETLOCAL", "STK_SETLOCAL_BOX", "STK_SETLOCAL_UNBOX"):
            self._flush_mret_stmt(st, emit)
            val = st.pop()
            vexpr = val.materialize()
            if val.table is not None:
                val.table.escaped_expr = IdentifierExpr(name=self._local_name(a))
            self._emit_local_write(a, vexpr, emit, st, allow_inline_decl=allow_inline_decl)
            return
        if kind in ("REG_SETLOCAL", "REG_SETLOCAL_BOX", "REG_SETLOCAL_UNBOX"):
            self._flush_mret_stmt(st, emit)
            loc_idx = insn.slot(spec.dst_slot or 2)
            src_reg = insn.slot(spec.src_slot or 3)
            val = st.get_reg(src_reg)
            vexpr = val.materialize()
            lname = self._local_name(loc_idx)
            if val.table is not None:
                val.table.escaped_expr = IdentifierExpr(name=lname)
            had_call = val.table is None and _expr_has_call(val.expr)
            self._emit_local_write(
                loc_idx,
                vexpr,
                emit,
                st,
                allow_inline_decl=allow_inline_decl,
                skip_reg=src_reg if had_call else None,
            )
            if had_call:
                st.set_reg(src_reg, _Val(expr=IdentifierExpr(name=lname)))
            return

        if kind == "STK_GETUPVAL_BOX":
            uname = self.upval_names[a - 1] if 1 <= a <= len(self.upval_names) else f"_upv{a}"
            st.push(_Val(expr=IdentifierExpr(name=uname)))
            return
        if kind == "REG_GETUPVAL_BOX":
            upv_idx = insn.slot(spec.src_slot or 2)
            dst_reg = insn.slot(spec.dst_slot or 3)
            uname = self.upval_names[upv_idx - 1] if 1 <= upv_idx <= len(self.upval_names) else f"_upv{upv_idx}"
            st.set_reg(dst_reg, _Val(expr=IdentifierExpr(name=uname)))
            return
        if kind == "STK_GETUPVAL_RAW":
            uname = self.upval_names[a - 1] if 1 <= a <= len(self.upval_names) else f"_upv{a}"
            st.push(_Val(expr=IdentifierExpr(name=uname), box_ref=_BoxedVarRef("upval", a, uname)))
            return
        if kind == "REG_GETUPVAL_RAW":
            upv_idx = insn.slot(spec.src_slot or 2)
            dst_reg = insn.slot(spec.dst_slot or 3)
            uname = self.upval_names[upv_idx - 1] if 1 <= upv_idx <= len(self.upval_names) else f"_upv{upv_idx}"
            st.set_reg(dst_reg, _Val(expr=IdentifierExpr(name=uname), box_ref=_BoxedVarRef("upval", upv_idx, uname)))
            return
        if kind in ("STK_SETUPVAL_BOX", "REG_SETUPVAL_BOX"):
            self._flush_mret_stmt(st, emit)
            upv_idx = a if kind == "STK_SETUPVAL_BOX" else insn.slot(spec.dst_slot or 2)
            uname = self.upval_names[upv_idx - 1] if 1 <= upv_idx <= len(self.upval_names) else f"_upv{upv_idx}"
            val = st.pop() if kind == "STK_SETUPVAL_BOX" else st.get_reg(insn.slot(spec.src_slot or 3))
            self._snapshot_side_effect_guard(st, uname, emit)
            emit.append(AssignStmt(targets=[IdentifierExpr(name=uname)], values=[val.materialize()]))
            return

        if kind == "STK_DUP":
            top = st.peek()
            if _expr_has_call(top.expr) or top.table is not None:
                tname = self._new_temp()
                emit.append(LocalStmt(names=[LocalName(name=tname)], values=[top.materialize()]))
                v = _Val(expr=IdentifierExpr(name=tname))
                st.stack[-1] = v
                st.push(v)
            else:
                st.push(_Val(expr=clone_ast(top.expr), box_ref=top.box_ref, is_pure=top.is_pure))
            return
        if kind == "STK_NIP":
            top = st.pop()
            st.pop()
            st.push(top)
            return
        if kind == "STK_SWAP":
            x = st.pop()
            y = st.pop()
            st.push(x)
            st.push(y)
            return
        if kind == "STK_POPN":
            for _ in range(a):
                popped = st.pop()
                if popped.mret_slot is None and _expr_has_call(popped.expr):
                    emit.append(CallStmt(call=popped.expr))
            return
        if kind == "REG_MOVE":
            src_reg = insn.slot(spec.src_slot or 2)
            dst_reg = insn.slot(spec.dst_slot or 3)
            val = st.get_reg(src_reg)
            if _expr_has_call(val.expr):
                tname = self._new_temp()
                emit.append(LocalStmt(names=[LocalName(name=tname)], values=[val.materialize()]))
                nv = _Val(expr=IdentifierExpr(name=tname))
                st.set_reg(src_reg, nv)
                st.set_reg(dst_reg, nv)
            else:
                st.set_reg(
                    dst_reg,
                    _Val(
                        expr=clone_ast(val.expr),
                        table=val.table,
                        method_target=val.method_target,
                        mret_slot=val.mret_slot,
                        box_ref=val.box_ref,
                        is_pure=val.is_pure,
                    ),
                )
            return
        if kind == "REG_SWAP":
            r1 = insn.slot(spec.left_slot or 2)
            r2 = insn.slot(spec.right_slot or 3)
            v1 = st.get_reg(r1)
            v2 = st.get_reg(r2)
            st.set_reg(r1, v2)
            st.set_reg(r2, v1)
            return

        if kind == "STK_UNOP":
            x = st.pop()
            st.push(_Val(expr=_unop_expr(spec.op or "-", x.materialize()), is_pure=x.is_pure))
            return
        if kind == "REG_UNOP":
            x = st.get_reg(insn.slot(spec.src_slot or 3))
            st.set_reg(insn.slot(spec.dst_slot or 2), _Val(expr=_unop_expr(spec.op or "-", x.materialize()), is_pure=x.is_pure))
            return
        if kind == "STK_BINOP":
            rhs = st.pop()
            lhs = st.pop()
            if spec.swap_operands:
                lhs, rhs = rhs, lhs
            st.push(_Val(expr=_binop_expr(spec.op or "+", lhs.materialize(), rhs.materialize()), is_pure=(lhs.is_pure and rhs.is_pure)))
            return
        if kind == "REG_BINOP":
            dst_reg = insn.slot(spec.dst_slot or 2)
            lreg = insn.slot(spec.left_slot or 3)
            rreg = insn.slot(spec.right_slot or 4)
            lhs = st.get_reg(lreg)
            rhs = st.get_reg(rreg)
            st.set_reg(dst_reg, _Val(expr=_binop_expr(spec.op or "+", lhs.materialize(), rhs.materialize()), is_pure=(lhs.is_pure and rhs.is_pure)))
            return

        if kind == "STK_SELF_K":
            obj = st.pop()
            if _expr_has_call(obj.expr) or obj.table is not None:
                tname = self._new_temp("_obj")
                emit.append(LocalStmt(names=[LocalName(name=tname)], values=[obj.materialize()]))
                obj = _Val(expr=IdentifierExpr(name=tname))
            mname = str(insn.const_val)
            st.push(_Val(expr=_table_access(obj.materialize(), _lit_expr(mname)), method_target=_MethodTarget(obj.materialize(), mname)))
            st.push(obj)
            return
        if kind == "REG_SELF_K":
            obj = st.get_reg(b)
            if _expr_has_call(obj.expr) or obj.table is not None:
                tname = self._new_temp("_obj")
                emit.append(LocalStmt(names=[LocalName(name=tname)], values=[obj.materialize()]))
                obj = _Val(expr=IdentifierExpr(name=tname))
            mname = str(insn.const_val)
            st.set_reg(c, _Val(expr=_table_access(obj.materialize(), _lit_expr(mname)), method_target=_MethodTarget(obj.materialize(), mname)))
            st.set_reg(c + 1, obj)
            return

        if kind == "STK_CLOSURE":
            up_vals = [st.pop() for _ in range(b)][::-1]
            st.push(_Val(expr=self._lift_child_closure(a, up_vals)))
            return
        if kind == "REG_CLOSURE":
            up_vals = [st.get_reg(c + i) for i in range(b)]
            st.set_reg(c, _Val(expr=self._lift_child_closure(a, up_vals)))
            return

        if kind == "STK_VARARG":
            self._flush_mret_stmt(st, emit)
            st.mret = _PendingMRet(call_id=self._new_call_id(), expr=VarargExpr(), is_vararg=True)
            return

        if kind in ("STK_CALL", "STK_CALL_VAR"):
            args_vals = [st.pop() for _ in range(a)][::-1]
            fn_val = st.pop()
            arg_exprs = [v.materialize() for v in args_vals]
            if kind == "STK_CALL_VAR" and st.mret is not None:
                arg_exprs.extend(clone_ast(e) for e in st.mret.fixed_prefix)
                arg_exprs.append(clone_ast(st.mret.expr))
                st.mret.consumed = True
                st.mret = None
            else:
                self._flush_mret_stmt(st, emit)

            call_expr = self._build_call_expr(fn_val, arg_exprs)
            self._snapshot_side_effect_guard(st, None, emit)
            if b == 1:
                st.push(_Val(expr=call_expr, is_pure=False))
                st.mret = _PendingMRet(call_id=self._new_call_id(), expr=call_expr, consumed=True)
            else:
                st.mret = _PendingMRet(call_id=self._new_call_id(), expr=call_expr, consumed=False)
            return

        if kind in ("REG_CALL", "REG_CALL_VAR"):
            fn_val = st.get_reg(a)
            args_vals = [st.get_reg(a + i) for i in range(1, b + 1)]
            arg_exprs = [v.materialize() for v in args_vals]
            if kind == "REG_CALL_VAR" and st.mret is not None:
                arg_exprs.extend(clone_ast(e) for e in st.mret.fixed_prefix)
                arg_exprs.append(clone_ast(st.mret.expr))
                st.mret.consumed = True
                st.mret = None
            else:
                self._flush_mret_stmt(st, emit)

            call_expr = self._build_call_expr(fn_val, arg_exprs)
            self._snapshot_side_effect_guard(st, None, emit)
            if c > 0:
                st.set_reg(c, _Val(expr=call_expr, is_pure=False))
                st.mret = _PendingMRet(call_id=self._new_call_id(), expr=call_expr, consumed=True)
            else:
                st.mret = _PendingMRet(call_id=self._new_call_id(), expr=call_expr, consumed=False)
            return

        if kind in ("STK_EXPAND_MVAR", "REG_EXPAND_MVAR"):
            nwant = a
            nfixed = b
            if kind == "STK_EXPAND_MVAR":
                fixed_vals = [st.pop() for _ in range(nfixed)][::-1]
            else:
                fixed_vals = [st.get_reg(c + i) for i in range(1, nfixed + 1)]

            mret_node = st.mret
            if mret_node is not None:
                mret_node.consumed = True
            need_from_mret = max(0, nwant - len(fixed_vals))

            bound_vars: list[str] = []
            if mret_node is not None and need_from_mret >= 2:
                bound_vars = [self._new_temp("_r") for _ in range(need_from_mret)]
                emit.append(LocalStmt(names=[LocalName(name=vn) for vn in bound_vars], values=[clone_ast(mret_node.expr)]))
                st.mret = None

            out_vals: list[_Val] = list(fixed_vals)
            for idx in range(need_from_mret):
                if mret_node is None:
                    out_vals.append(_Val(expr=NilLiteral()))
                elif need_from_mret == 1:
                    out_vals.append(_Val(expr=clone_ast(mret_node.expr), mret_slot=_MultiRetSlot(clone_ast(mret_node.expr), 1, mret_node.call_id), is_pure=False))
                else:
                    out_vals.append(_Val(expr=IdentifierExpr(name=bound_vars[idx])))

            while len(out_vals) < nwant:
                out_vals.append(_Val(expr=NilLiteral()))
            if kind == "STK_EXPAND_MVAR":
                for v in out_vals[:nwant]:
                    st.push(v)
            else:
                for i in range(nwant):
                    st.set_reg(c + 1 + i, out_vals[i])
            return

        if kind in ("STK_PACK_MVAR", "REG_PACK_MVAR"):
            if kind == "STK_PACK_MVAR":
                fixed_exprs = [st.pop().materialize() for _ in range(b)][::-1]
            else:
                fixed_exprs = [st.get_reg(c + i).materialize() for i in range(1, b + 1)]
            if st.mret is not None:
                st.mret = _PendingMRet(
                    call_id=st.mret.call_id,
                    expr=st.mret.expr,
                    fixed_prefix=fixed_exprs + st.mret.fixed_prefix,
                    consumed=False,
                    is_vararg=st.mret.is_vararg,
                )
            elif fixed_exprs:
                st.mret = _PendingMRet(
                    call_id=self._new_call_id(),
                    expr=fixed_exprs[-1],
                    fixed_prefix=fixed_exprs[:-1],
                    consumed=False,
                )
            return

        if kind in ("STK_GETMRET", "STK_GETMRET1", "REG_GETMRET", "REG_GETMRET1"):
            slot_idx = a if kind in ("STK_GETMRET", "REG_GETMRET") else 1
            if st.mret is not None:
                st.mret.consumed = True
                if slot_idx <= len(st.mret.fixed_prefix):
                    expr_i = clone_ast(st.mret.fixed_prefix[slot_idx - 1])
                    val = _Val(expr=expr_i)
                else:
                    m_idx = slot_idx - len(st.mret.fixed_prefix)
                    expr_base = clone_ast(st.mret.expr)
                    val = _Val(
                        expr=expr_base if m_idx == 1 else NilLiteral(),
                        mret_slot=_MultiRetSlot(expr=expr_base, slot_idx=m_idx, source_call_id=st.mret.call_id),
                        is_pure=False,
                    )
            else:
                val = _Val(expr=NilLiteral())
            if kind in ("STK_GETMRET", "STK_GETMRET1"):
                st.push(val)
            elif kind == "REG_GETMRET":
                st.set_reg(b, val)
            else:
                st.set_reg(a, val)
            return

    def _build_call_expr(self, fn_val: _Val, args: list[Expr]) -> Expr:
        if fn_val.method_target is not None and args:
            return MethodCallExpr(
                receiver=clone_ast(fn_val.method_target.obj_expr),
                method=fn_val.method_target.method,
                args=args[1:],
            )
        return CallExpr(callee=fn_val.materialize(), args=args)

    def _emit_terminator_return(self, insn: DecodedInsn, st: _VMState, emit: list[Statement]) -> None:
        kind = insn.spec.kind
        a, b = insn.a, insn.b
        if kind == "STK_RETURN":
            vals = [st.pop().materialize() for _ in range(a)][::-1]
            self._flush_mret_stmt(st, emit)
            emit.append(ReturnStmt(values=vals))
            return
        if kind == "REG_RETURN":
            vals = [st.get_reg(a + i).materialize() for i in range(1, b + 1)]
            self._flush_mret_stmt(st, emit)
            emit.append(ReturnStmt(values=vals))
            return
        if kind in ("STK_RETURN_VAR", "REG_RETURN_VAR"):
            vals = (
                [st.pop().materialize() for _ in range(a)][::-1]
                if kind == "STK_RETURN_VAR"
                else [st.get_reg(a + i).materialize() for i in range(1, b + 1)]
            )
            if st.mret is not None:
                vals.extend(clone_ast(e) for e in st.mret.fixed_prefix)
                vals.append(clone_ast(st.mret.expr))
                st.mret.consumed = True
                st.mret = None
            emit.append(ReturnStmt(values=vals))
            return
        if kind == "RETURN_ZERO_MVAR":
            vals: list[Expr] = []
            if st.mret is not None:
                vals.extend(clone_ast(e) for e in st.mret.fixed_prefix)
                vals.append(clone_ast(st.mret.expr))
                st.mret.consumed = True
                st.mret = None
            emit.append(ReturnStmt(values=vals))
            return
        if kind in ("STK_TAILCALL", "STK_TAILCALL_VAR"):
            args_vals = [st.pop() for _ in range(a)][::-1]
            fn_val = st.pop()
            arg_exprs = [v.materialize() for v in args_vals]
            if kind == "STK_TAILCALL_VAR" and st.mret is not None:
                arg_exprs.extend(clone_ast(e) for e in st.mret.fixed_prefix)
                arg_exprs.append(clone_ast(st.mret.expr))
                st.mret.consumed = True
                st.mret = None
            else:
                self._flush_mret_stmt(st, emit)
            emit.append(ReturnStmt(values=[self._build_call_expr(fn_val, arg_exprs)]))
            return
        if kind in ("REG_TAILCALL", "REG_TAILCALL_VAR"):
            fn_val = st.get_reg(a)
            args_vals = [st.get_reg(a + i) for i in range(1, b + 1)]
            arg_exprs = [v.materialize() for v in args_vals]
            if kind == "REG_TAILCALL_VAR" and st.mret is not None:
                arg_exprs.extend(clone_ast(e) for e in st.mret.fixed_prefix)
                arg_exprs.append(clone_ast(st.mret.expr))
                st.mret.consumed = True
                st.mret = None
            else:
                self._flush_mret_stmt(st, emit)
            emit.append(ReturnStmt(values=[self._build_call_expr(fn_val, arg_exprs)]))
            return

    def _collect_reachable(self, start_ki: int, stop_kis: set[int]) -> set[int]:
        seen: set[int] = set()
        stack = [start_ki]
        while stack:
            ki = stack.pop()
            if ki in seen or ki in stop_kis or ki not in self.by_ki:
                continue
            seen.add(ki)
            if ki in self.num_for_headers:
                _, _, _, exit_ki = self.num_for_headers[ki]
                stack.append(exit_ki)
                continue
            if ki in self.gen_for_headers:
                _, _, _, exit_ki = self.gen_for_headers[ki]
                stack.append(exit_ki)
                continue
            ins = self.by_ki[ki]
            k = ins.spec.sub_ops[-1].kind if ins.spec.sub_ops else ins.spec.kind
            if k in (
                "STK_RETURN", "STK_RETURN_VAR", "REG_RETURN", "REG_RETURN_VAR",
                "RETURN_ZERO_MVAR", "STK_TAILCALL", "STK_TAILCALL_VAR",
                "REG_TAILCALL", "REG_TAILCALL_VAR",
            ):
                continue
            if k == "STK_JMP":
                if ins.jump_target is not None:
                    stack.append(ins.jump_target)
                continue
            if k in ("STK_JMPF", "STK_JMPT", "REG_JMPF", "REG_JMPT", "FORCHECK", "TFORLOOP"):
                stack.append(ki + 1)
                if ins.jump_target is not None:
                    stack.append(ins.jump_target)
                continue
            if k == "FORSTEP":
                if ins.jump_target is not None:
                    stack.append(ins.jump_target)
                if ins.alt_jump_target is not None:
                    stack.append(ins.alt_jump_target)
                continue
            stack.append(ki + 1)
        return seen

    def _find_merge_ki(self, branch_a: int, branch_b: int, stop_kis: set[int]) -> int | None:
        r_a = self._collect_reachable(branch_a, stop_kis)
        r_b = self._collect_reachable(branch_b, stop_kis)
        common = [k for k in (r_a & r_b) if k >= min(branch_a, branch_b)]
        return min(common) if common else None

    def _try_extract_short_circuit(
        self,
        br_ins: DecodedInsn,
        cond_expr: Expr,
        br_state: _VMState,
        stop_kis: set[int],
    ) -> tuple[Expr, int, _VMState] | None:
        k = br_ins.spec.kind
        if k not in ("REG_JMPT", "REG_JMPF"):
            return None
        tgt_ki = br_ins.jump_target
        fall_ki = br_ins.ki + 1
        if tgt_ki is None or tgt_ki <= fall_ki or tgt_ki in stop_kis:
            return None

        tgt_ins = self.by_ki.get(tgt_ki)
        if tgt_ins is None or tgt_ins.spec.kind not in ("REG_JMPF", "REG_JMPT"):
            return None
        test_reg = tgt_ins.a

        sim = br_state.clone()
        dummy_emit: list[Statement] = []
        cur = fall_ki
        steps = 0
        while cur != tgt_ki and steps < 25:
            steps += 1
            ins = self.by_ki.get(cur)
            if ins is None or (ins.spec.kind == "STK_JMP" and ins.jump_target == tgt_ki):
                if ins and ins.spec.kind == "STK_JMP":
                    cur = tgt_ki
                    break
                return None
            sk = ins.spec.kind
            if sk in (
                "REG_CALL", "REG_CALL_VAR", "STK_CALL", "STK_CALL_VAR",
                "REG_SETLOCAL", "REG_SETLOCAL_BOX", "REG_SETLOCAL_UNBOX",
                "STK_SETLOCAL", "STK_SETLOCAL_BOX", "STK_SETLOCAL_UNBOX",
                "REG_SETGLOBAL", "STK_SETGLOBAL", "REG_SETUPVAL_BOX", "STK_SETUPVAL_BOX",
                "REG_SETTABLE", "STK_SETTABLE_POP", "STK_SETTABLE_KEEP",
                "REG_JMPF", "REG_JMPT", "STK_JMPF", "STK_JMPT", "STK_JMP",
                "FORPREP_REG_BOX", "FORPREP_STK_BOX", "TFORPREP_REG", "TFORPREP_STK",
                "REG_RETURN", "STK_RETURN", "RETURN_ZERO_MVAR",
            ):
                return None
            self._exec_op(ins.spec, ins, sim, dummy_emit, allow_inline_decl=False)
            if dummy_emit:
                return None
            cur += 1

        if cur != tgt_ki:
            return None

        left_val = br_state.get_reg(test_reg).materialize()
        right_val = sim.get_reg(test_reg).materialize()
        op = "or" if k == "REG_JMPT" else "and"
        combined = BinaryExpr(op=op, left=left_val, right=right_val)
        sim.set_reg(test_reg, _Val(expr=combined))
        return combined, tgt_ki, sim

    def _lift_linear_or_cfg(
        self,
        start_ki: int,
        stop_kis: set[int],
        loop_exit_ki: int | None,
        init_state: _VMState,
        *,
        allow_inline_decl: bool = False,
        visited_headers: set[int] | None = None,
    ) -> _StructuredRegion:
        emit: list[Statement] = []
        st = init_state.clone()
        ki: int | None = start_ki
        seen_hdrs = set(visited_headers or ())

        while ki is not None and ki not in stop_kis:
            if ki not in self.by_ki:
                break

            if ki in self.num_for_headers:
                loc_a, check_ki, step_ki, exit_ki = self.num_for_headers[ki]
                prep_ins = self.by_ki[ki]
                self._flush_mret_stmt(st, emit)
                if prep_ins.spec.kind == "FORPREP_STK_BOX":
                    step_e = st.pop().materialize()
                    stop_e = st.pop().materialize()
                    start_e = st.pop().materialize()
                else:
                    b = prep_ins.b
                    start_e = st.get_reg(b).materialize()
                    stop_e = st.get_reg(b + 1).materialize()
                    step_e = st.get_reg(b + 2).materialize()
                step_node = None if (isinstance(step_e, NumberLiteral) and step_e.value == 1) else step_e
                lvar_name = self._local_name(loc_a)
                self.declared_locals.add(loc_a)

                body_stop = stop_kis | {step_ki, exit_ki}
                body_res = self._lift_linear_or_cfg(
                    check_ki + 1,
                    body_stop,
                    exit_ki,
                    _VMState(self),
                    allow_inline_decl=True,
                )
                self._flush_mret_stmt(st, emit)
                emit.append(
                    NumericForStmt(
                        var=LocalName(name=lvar_name),
                        start=start_e,
                        stop=stop_e,
                        step=step_node,
                        body=Block(statements=body_res.stmts),
                    )
                )
                st.regs.clear()
                st.stack.clear()
                st.mret = None
                ki = exit_ki
                continue

            if ki in self.gen_for_headers:
                loc_a, loop_ki, nvars, exit_ki = self.gen_for_headers[ki]
                prep_ins = self.by_ki[ki]
                if prep_ins.spec.kind == "TFORPREP_STK":
                    v_ctrl = st.pop()
                    v_state = st.pop()
                    v_iter = st.pop()
                else:
                    b = prep_ins.b
                    v_iter = st.get_reg(b)
                    v_state = st.get_reg(b + 1)
                    v_ctrl = st.get_reg(b + 2)

                if (
                    v_iter.mret_slot is not None
                    and v_state.mret_slot is not None
                    and v_iter.mret_slot.source_call_id == v_state.mret_slot.source_call_id
                ):
                    iter_exprs = [clone_ast(v_iter.mret_slot.expr)]
                elif (
                    v_state.mret_slot is None
                    and isinstance(v_state.expr, NilLiteral)
                    and isinstance(v_ctrl.expr, NilLiteral)
                ):
                    iter_exprs = [v_iter.materialize()]
                else:
                    raw_its = [v_iter.materialize(), v_state.materialize(), v_ctrl.materialize()]
                    while len(raw_its) > 1 and isinstance(raw_its[-1], NilLiteral):
                        raw_its.pop()
                    iter_exprs = raw_its

                st.mret = None

                lvars: list[LocalName] = []
                for idx_off in range(nvars):
                    vloc = loc_a + 3 + idx_off
                    self.declared_locals.add(vloc)
                    lvars.append(LocalName(name=self._local_name(vloc)))

                back_jmp_kis: set[int] = set()
                for cand_ki in range(loop_ki + 1, exit_ki):
                    cins = self.by_ki.get(cand_ki)
                    if cins is None:
                        continue
                    ckind = cins.spec.sub_ops[-1].kind if cins.spec.sub_ops else cins.spec.kind
                    if ckind == "STK_JMP" and cins.jump_target is not None and cins.jump_target <= loop_ki:
                        back_jmp_kis.add(cand_ki)

                body_stop = stop_kis | back_jmp_kis | {exit_ki, loop_ki}
                body_res = self._lift_linear_or_cfg(
                    loop_ki + 1,
                    body_stop,
                    exit_ki,
                    _VMState(self),
                    allow_inline_decl=True,
                )
                emit.append(
                    GenericForStmt(
                        vars=lvars,
                        iterators=iter_exprs,
                        body=Block(statements=body_res.stmts),
                    )
                )
                st.regs.clear()
                st.stack.clear()
                st.mret = None
                ki = exit_ki
                continue

            ins = self.by_ki[ki]
            k = ins.spec.kind

            # If this instruction is a fused superop whose trailing sub-op is a branch/jump,
            # execute all preceding sub-ops sequentially first, then handle the control-flow tail.
            if ins.spec.sub_ops and ins.spec.sub_ops[-1].kind in (
                "STK_JMP", "STK_JMPF", "STK_JMPT", "REG_JMPF", "REG_JMPT",
            ):
                for sub in ins.spec.sub_ops[:-1]:
                    self._exec_op(sub, ins, st, emit, allow_inline_decl=allow_inline_decl)
                k = ins.spec.sub_ops[-1].kind

            if k == "STK_JMP":
                self._flush_mret_stmt(st, emit)
                tgt = ins.jump_target
                if loop_exit_ki is not None and tgt == loop_exit_ki:
                    emit.append(BreakStmt())
                    return _StructuredRegion(stmts=emit, next_ki=None, out_state=st)
                if tgt is None or tgt in stop_kis or tgt <= ki:
                    return _StructuredRegion(stmts=emit, next_ki=tgt, out_state=st)
                ki = tgt
                continue

            if k in (
                "STK_RETURN", "STK_RETURN_VAR", "REG_RETURN", "REG_RETURN_VAR",
                "RETURN_ZERO_MVAR", "STK_TAILCALL", "STK_TAILCALL_VAR",
                "REG_TAILCALL", "REG_TAILCALL_VAR",
            ):
                self._emit_terminator_return(ins, st, emit)
                return _StructuredRegion(stmts=emit, next_ki=None, out_state=None)

            if k in ("STK_JMPF", "STK_JMPT", "REG_JMPF", "REG_JMPT"):
                self._flush_mret_stmt(st, emit)
                cond_val = st.pop() if k in ("STK_JMPF", "STK_JMPT") else st.get_reg(ins.a)
                cond_expr = cond_val.materialize()

                sc_res = self._try_extract_short_circuit(ins, cond_expr, st, stop_kis)
                if sc_res is not None:
                    _, next_branch_ki, next_state = sc_res
                    st = next_state
                    ki = next_branch_ki
                    continue

                fall_ki = ki + 1
                tgt_ki = ins.jump_target or fall_ki
                is_jmpf = k in ("STK_JMPF", "REG_JMPF")
                true_ki = fall_ki if is_jmpf else tgt_ki
                false_ki = tgt_ki if is_jmpf else fall_ki

                back_edge_ki = self._find_while_backedge(ki, true_ki, false_ki, stop_kis)
                if back_edge_ki is not None and ki not in seen_hdrs:
                    seen_hdrs.add(ki)
                    if is_jmpf:
                        loop_cond = cond_expr
                        body_entry = true_ki
                        after_ki = false_ki
                    else:
                        loop_cond = UnaryExpr(op="not", operand=cond_expr)
                        body_entry = false_ki
                        after_ki = true_ki
                    loop_stop = stop_kis | {ki, back_edge_ki, after_ki}
                    body_res = self._lift_linear_or_cfg(
                        body_entry,
                        loop_stop,
                        after_ki,
                        _VMState(self),
                        allow_inline_decl=True,
                        visited_headers=seen_hdrs,
                    )
                    emit.append(WhileStmt(condition=loop_cond, body=Block(statements=body_res.stmts)))
                    st.regs.clear()
                    st.stack.clear()
                    st.mret = None
                    ki = after_ki
                    continue

                merge_ki = self._find_merge_ki(true_ki, false_ki, stop_kis)
                branch_stop = set(stop_kis)
                if merge_ki is not None:
                    branch_stop.add(merge_ki)

                clauses: list[IfClause] = []
                else_body: Block | None = None
                then_state = st.clone()
                else_state = st.clone()

                if true_ki in branch_stop and false_ki not in branch_stop:
                    f_res = self._lift_linear_or_cfg(false_ki, branch_stop, loop_exit_ki, else_state, allow_inline_decl=True, visited_headers=seen_hdrs)
                    clauses.append(IfClause(condition=UnaryExpr(op="not", operand=cond_expr), body=Block(statements=f_res.stmts)))
                    merged_state = self._reconcile_branch_states(clauses[0].body.statements, f_res.out_state, None, then_state, emit, merge_ki)
                else:
                    t_res = self._lift_linear_or_cfg(true_ki, branch_stop, loop_exit_ki, then_state, allow_inline_decl=True, visited_headers=seen_hdrs)
                    clauses.append(IfClause(condition=cond_expr, body=Block(statements=t_res.stmts)))
                    if false_ki not in branch_stop:
                        f_res = self._lift_linear_or_cfg(false_ki, branch_stop, loop_exit_ki, else_state, allow_inline_decl=True, visited_headers=seen_hdrs)
                        if f_res.stmts:
                            if len(f_res.stmts) == 1 and isinstance(f_res.stmts[0], IfStmt):
                                inner_if = f_res.stmts[0]
                                clauses.extend(inner_if.clauses)
                                else_body = inner_if.else_body
                            else:
                                else_body = Block(statements=f_res.stmts)
                        merged_state = self._reconcile_branch_states(
                            clauses[0].body.statements,
                            t_res.out_state,
                            else_body.statements if else_body else None,
                            f_res.out_state,
                            emit,
                            merge_ki,
                        )
                    else:
                        merged_state = self._reconcile_branch_states(
                            clauses[0].body.statements,
                            t_res.out_state,
                            None,
                            else_state,
                            emit,
                            merge_ki,
                        )

                emit.append(IfStmt(clauses=clauses, else_body=else_body))
                st = merged_state
                if merge_ki is None:
                    return _StructuredRegion(stmts=emit, next_ki=None, out_state=None)
                ki = merge_ki
                continue

            self._exec_op(ins.spec, ins, st, emit, allow_inline_decl=allow_inline_decl)
            ki += 1

        self._flush_mret_stmt(st, emit)
        return _StructuredRegion(stmts=emit, next_ki=ki, out_state=st)

    def _find_while_backedge(
        self,
        hdr_ki: int,
        true_ki: int,
        false_ki: int,
        stop_kis: set[int],
    ) -> int | None:
        limit = max(true_ki, false_ki)
        for cand_ki in range(hdr_ki + 1, self.n_insns + 1):
            if cand_ki in stop_kis:
                break
            cins = self.by_ki.get(cand_ki)
            if cins is None:
                continue
            ckind = cins.spec.sub_ops[-1].kind if cins.spec.sub_ops else cins.spec.kind
            if ckind == "STK_JMP" and cins.jump_target is not None:
                if cins.jump_target <= hdr_ki and cand_ki >= limit:
                    if hdr_ki - cins.jump_target <= 3:
                        return cand_ki
        return None

    def _reconcile_branch_states(
        self,
        then_stmts: list[Statement],
        then_out: _VMState | None,
        else_stmts: list[Statement] | None,
        else_out: _VMState | None,
        pre_emit: list[Statement],
        merge_ki: int | None,
    ) -> _VMState:
        if then_out is None and else_out is None:
            return _VMState(self)
        if then_out is None and else_out is not None:
            return else_out.clone()
        if else_out is None and then_out is not None:
            return then_out.clone()

        assert then_out is not None and else_out is not None
        merged = then_out.clone()
        diff_regs: list[int] = []
        all_regs = set(then_out.regs.keys()) | set(else_out.regs.keys())
        for r in sorted(all_regs):
            e1 = then_out.get_reg(r).materialize()
            e2 = else_out.get_reg(r).materialize()
            if repr(e1) != repr(e2):
                diff_regs.append(r)

        live_diffs = [r for r in diff_regs if merge_ki is not None and self._regs_used_after(merge_ki, {r})]
        if live_diffs:
            for r in live_diffs:
                tname = self._new_temp("_r")
                then_expr = then_out.get_reg(r).materialize()
                else_expr = else_out.get_reg(r).materialize()
                if else_stmts is None:
                    # One branch is fallthrough/empty: seed temp with fallthrough value before `if`!
                    pre_emit.append(LocalStmt(names=[LocalName(name=tname)], values=[else_expr]))
                    then_stmts.append(AssignStmt(targets=[IdentifierExpr(name=tname)], values=[then_expr]))
                else:
                    pre_emit.append(LocalStmt(names=[LocalName(name=tname)], values=[]))
                    then_stmts.append(AssignStmt(targets=[IdentifierExpr(name=tname)], values=[then_expr]))
                    else_stmts.append(AssignStmt(targets=[IdentifierExpr(name=tname)], values=[else_expr]))
                merged.set_reg(r, _Val(expr=IdentifierExpr(name=tname)))

        if then_out.stack and len(then_out.stack) == len(else_out.stack):
            for idx in range(len(then_out.stack)):
                e1 = then_out.stack[idx].materialize()
                e2 = else_out.stack[idx].materialize()
                if repr(e1) != repr(e2):
                    if else_stmts is not None:
                        tname = self._new_temp("_s")
                        pre_emit.append(LocalStmt(names=[LocalName(name=tname)], values=[]))
                        then_stmts.append(AssignStmt(targets=[IdentifierExpr(name=tname)], values=[e1]))
                        else_stmts.append(AssignStmt(targets=[IdentifierExpr(name=tname)], values=[e2]))
                        merged.stack[idx] = _Val(expr=IdentifierExpr(name=tname))
                    else:
                        tname = self._new_temp("_s")
                        pre_emit.append(LocalStmt(names=[LocalName(name=tname)], values=[e2]))
                        then_stmts.append(AssignStmt(targets=[IdentifierExpr(name=tname)], values=[e1]))
                        merged.stack[idx] = _Val(expr=IdentifierExpr(name=tname))

        return merged

    def _regs_used_after(self, start_ki: int, reg_set: set[int]) -> bool:
        watched = set(reg_set)
        for ki in range(start_ki, min(self.n_insns + 1, start_ki + 20)):
            if not watched:
                return False
            ins = self.by_ki.get(ki)
            if ins is None:
                continue
            a, b, c = ins.a, ins.b, ins.c
            for sub in (ins.spec.sub_ops or (ins.spec,)):
                sk = sub.kind
                reads: set[int] = set()
                writes: set[int] = set()
                terminates = False
                if sk in ("REG_LOADK", "REG_GETGLOBAL"):
                    writes.add(ins.slot(sub.dst_slot or 3))
                elif sk in ("REG_LOADNIL", "REG_LOADBOOL", "REG_NEWTABLE"):
                    writes.add(ins.slot(sub.dst_slot or 2))
                elif sk == "REG_GETMRET1":
                    writes.add(a)
                elif sk in ("REG_GETLOCAL", "REG_GETLOCAL_BOX", "REG_GETUPVAL_RAW", "REG_GETUPVAL_BOX"):
                    writes.add(ins.slot(sub.dst_slot or 3))
                elif sk == "REG_GETMRET":
                    writes.add(b)
                elif sk == "REG_MOVE":
                    reads.add(ins.slot(sub.src_slot or 2))
                    writes.add(ins.slot(sub.dst_slot or 3))
                elif sk == "REG_SWAP":
                    reads.update((ins.slot(sub.left_slot or 2), ins.slot(sub.right_slot or 3)))
                elif sk == "REG_UNOP":
                    reads.add(ins.slot(sub.src_slot or 3))
                    writes.add(ins.slot(sub.dst_slot or 2))
                elif sk == "REG_BINOP":
                    reads.update((ins.slot(sub.left_slot or 3), ins.slot(sub.right_slot or 4)))
                    writes.add(ins.slot(sub.dst_slot or 2))
                elif sk == "REG_GETTABLE":
                    reads.update((ins.slot(sub.left_slot or 3), ins.slot(sub.right_slot or 4)))
                    writes.add(ins.slot(sub.dst_slot or 2))
                elif sk == "REG_SETTABLE":
                    reads.update((ins.slot(sub.dst_slot or 2), ins.slot(sub.left_slot or 3), ins.slot(sub.right_slot or 4)))
                elif sk == "REG_SETLIST":
                    reads.update(range(a, a + c + 1))
                elif sk == "REG_SETLIST_VAR":
                    reads.add(a)
                elif sk == "REG_SELF_K":
                    reads.add(b)
                    writes.update((c, c + 1))
                elif sk == "REG_CLOSURE":
                    reads.update(range(c, c + b))
                    writes.add(c)
                elif sk in ("REG_CALL", "REG_CALL_VAR"):
                    reads.update(range(a, a + b + 1))
                    if c > 0:
                        writes.add(c)
                elif sk in ("REG_TAILCALL", "REG_TAILCALL_VAR"):
                    reads.update(range(a, a + b + 1))
                    terminates = True
                elif sk in ("REG_RETURN", "REG_RETURN_VAR"):
                    reads.update(range(a + 1, a + b + 1))
                    terminates = True
                elif sk == "RETURN_ZERO_MVAR":
                    terminates = True
                elif sk in ("REG_JMPF", "REG_JMPT"):
                    reads.add(a)
                elif sk in ("REG_SETLOCAL", "REG_SETLOCAL_BOX", "REG_SETLOCAL_UNBOX", "REG_SETGLOBAL", "REG_SETUPVAL_BOX"):
                    reads.add(ins.slot(sub.src_slot or 3))
                elif sk in ("REG_EXPAND_MVAR",):
                    reads.update(range(c + 1, c + b + 1))
                    writes.update(range(c + 1, c + a + 1))
                elif sk == "REG_PACK_MVAR":
                    reads.update(range(c + 1, c + b + 1))
                elif sk in ("FORPREP_REG_BOX", "TFORPREP_REG"):
                    reads.update((b, b + 1, b + 2))
                if reads & watched:
                    return True
                watched -= writes
                if terminates:
                    return False
                if sk in ("STK_JMP", "STK_JMPF", "STK_JMPT", "REG_JMPF", "REG_JMPT", "FORCHECK", "FORSTEP", "TFORLOOP"):
                    return bool(watched)
        return False


def _prune_unreachable_after_return(stmts: list[Statement]) -> list[Statement]:
    out: list[Statement] = []
    for st in stmts:
        if isinstance(st, IfStmt):
            for cl in st.clauses:
                cl.body.statements = _prune_unreachable_after_return(cl.body.statements)
            if st.else_body is not None:
                st.else_body.statements = _prune_unreachable_after_return(st.else_body.statements)
        elif isinstance(st, (WhileStmt, RepeatStmt, DoStmt, NumericForStmt, GenericForStmt)):
            st.body.statements = _prune_unreachable_after_return(st.body.statements)
        out.append(st)
        if isinstance(st, (ReturnStmt, BreakStmt)):
            break
    return out


def _contains_text(node: Any, needle: str) -> bool:
    for sub in _walk(node):
        if isinstance(sub, StringLiteral):
            t = sub.as_utf8_text()
            if t is not None and needle in t:
                return True
    return False


def _strip_nerix_prologue_and_selftest(stmts: list[Statement]) -> tuple[list[Statement], list[str]]:
    from deobfuscation.nerix.anti_tamper import strip_nerix_selftest_stmts

    return strip_nerix_selftest_stmts(stmts)


def _is_env_thunk(expr: Expr) -> bool:
    """Return True if `expr` is `getfenv` or `function() return _G/getfenv() end` with no side effects."""
    if isinstance(expr, IdentifierExpr) and expr.name == "getfenv":
        return True
    if isinstance(expr, FunctionExpr) and not expr.body.params and not expr.body.has_vararg:
        body = expr.body.body.statements
        if len(body) == 1 and isinstance(body[0], ReturnStmt) and len(body[0].values) == 1:
            rv = body[0].values[0]
            if isinstance(rv, IdentifierExpr) and rv.name == "_G":
                return True
            if (
                isinstance(rv, CallExpr)
                and isinstance(rv.callee, IdentifierExpr)
                and rv.callee.name == "getfenv"
                and not rv.args
            ):
                return True
    return False


def _is_pure_data_expr(expr: Expr, pure_data_locals: frozenset[str]) -> bool:
    """Return True if `expr` only evaluates/constructs non-callable literal or data-table values."""
    if isinstance(expr, (NilLiteral, BooleanLiteral, NumberLiteral, StringLiteral)):
        return True
    if isinstance(expr, IdentifierExpr):
        return expr.name in pure_data_locals
    if isinstance(expr, UnaryExpr):
        return _is_pure_data_expr(expr.operand, pure_data_locals)
    if isinstance(expr, BinaryExpr):
        return _is_pure_data_expr(expr.left, pure_data_locals) and _is_pure_data_expr(
            expr.right, pure_data_locals
        )
    if isinstance(expr, IndexExpr):
        return _is_pure_data_expr(expr.base, pure_data_locals) and _is_pure_data_expr(
            expr.index, pure_data_locals
        )
    if isinstance(expr, TableConstructorExpr):
        for fld in expr.fields:
            if fld.key is not None and not fld.is_name_key and not _is_pure_data_expr(fld.key, pure_data_locals):
                return False
            if not _is_pure_data_expr(fld.value, pure_data_locals):
                return False
        return True
    return False


def _is_self_contained_nonmutating_fn(fn_expr: FunctionExpr) -> bool:
    """Return True if `fn_expr` reads/writes no globals/upvalues and performs no table mutations."""
    if _collect_free_reads(fn_expr.body, include_target_writes=True):
        return False
    param_names = {p.name for p in fn_expr.body.params}
    safe_indexed_locals: set[str] = set()
    for sub in _walk(fn_expr.body.body):
        if isinstance(sub, AssignStmt):
            if any(not isinstance(t, IdentifierExpr) for t in sub.targets):
                return False
        elif isinstance(sub, LocalStmt):
            if len(sub.names) == 1 and len(sub.values) == 1:
                v = sub.values[0]
                if (
                    isinstance(v, (IndexExpr, MemberExpr))
                    and isinstance(v.base, IdentifierExpr)
                    and v.base.name in param_names
                ):
                    safe_indexed_locals.add(sub.names[0].name)
        elif isinstance(sub, MethodCallExpr):
            return False
        elif isinstance(sub, CallExpr):
            callee = sub.callee
            if isinstance(callee, IdentifierExpr):
                if callee.name not in _PURE_GLOBALS and callee.name not in safe_indexed_locals:
                    return False
            elif isinstance(callee, MemberExpr) and isinstance(callee.base, IdentifierExpr):
                if callee.base.name not in _PURE_GLOBAL_BASES:
                    return False
            else:
                return False
    return True


def _is_pure_metatable_dispatcher_init(expr: Expr) -> bool:
    """Return True if `expr` is `setmetatable({}, {__call = self_contained_fn, ...})`."""
    if not (
        isinstance(expr, CallExpr)
        and isinstance(expr.callee, IdentifierExpr)
        and expr.callee.name == "setmetatable"
        and len(expr.args) == 2
    ):
        return False
    tbl, mt = expr.args[0], expr.args[1]
    if not (isinstance(tbl, TableConstructorExpr) and not tbl.fields):
        return False
    if not isinstance(mt, TableConstructorExpr):
        return False
    for fld in mt.fields:
        if isinstance(fld.value, FunctionExpr):
            if not _is_self_contained_nonmutating_fn(fld.value):
                return False
        elif not isinstance(fld.value, (NilLiteral, BooleanLiteral, NumberLiteral, StringLiteral)):
            return False
    return True


def _is_pure_expr(
    expr: Expr,
    *,
    pure_bases: frozenset[str] = _PURE_GLOBAL_BASES,
    pure_fns: frozenset[str] = frozenset(),
    pure_alloc_expr_ok: bool = False,
) -> bool:
    if pure_alloc_expr_ok and _is_pure_metatable_dispatcher_init(expr):
        return True
    # Closure creation itself is pure — the body is not executed at the
    # definition site, so impurity inside the FunctionExpr must not make
    # the closure value impure. Otherwise dead-copy of an unused closure
    # (e.g. duplicate _t10) is never eliminated.
    if isinstance(expr, FunctionExpr):
        return True
    for sub in _walk(expr):
        # Do not walk into nested FunctionExpr bodies — they are separate
        # closures whose side effects happen only when called.
        if isinstance(sub, FunctionExpr):
            continue
        if isinstance(sub, TableConstructorExpr):
            # Table constructors that contain function values are still pure
            # allocations; skip their fields' function bodies already handled.
            pass
        if isinstance(sub, (CallExpr, MethodCallExpr)):
            if isinstance(sub, MethodCallExpr):
                return False
            callee = sub.callee
            if isinstance(callee, MemberExpr) and isinstance(callee.base, IdentifierExpr):
                if callee.base.name not in pure_bases:
                    return False
            elif isinstance(callee, IdentifierExpr):
                if callee.name not in _PURE_GLOBALS and callee.name not in pure_fns:
                    return False
            else:
                return False
    return True


def _collect_roblox_instance_locals(stmts: list[Statement], declared_locals: set[str]) -> frozenset[str]:
    """Collect locals that hold Roblox Instance objects (via Instance.new) or are aliases thereof."""
    # Direct instance creators
    direct: set[str] = set()
    for st in stmts:
        if isinstance(st, LocalStmt):
            for ln, val in zip(st.names, st.values):
                if isinstance(val, CallExpr) and isinstance(val.callee, MemberExpr) and isinstance(val.callee.base, IdentifierExpr):
                    if val.callee.base.name == "Instance" and val.callee.member == "new":
                        direct.add(ln.name)
        elif isinstance(st, AssignStmt) and len(st.targets) == 1 and len(st.values) == 1:
            t = st.targets[0]
            v = st.values[0]
            if isinstance(t, IdentifierExpr) and isinstance(v, CallExpr) and isinstance(v.callee, MemberExpr) and isinstance(v.callee.base, IdentifierExpr):
                if v.callee.base.name == "Instance" and v.callee.member == "new":
                    direct.add(t.name)
    # Propagate via alias chains: local a = b where b is instance => a is instance
    # Build alias graph
    alias_edges: list[tuple[str, str]] = []
    for st in stmts:
        if isinstance(st, LocalStmt) and len(st.names) == 1 and len(st.values) == 1:
            v = st.values[0]
            if isinstance(v, IdentifierExpr):
                alias_edges.append((st.names[0].name, v.name))
        elif isinstance(st, AssignStmt) and len(st.targets) == 1 and len(st.values) == 1:
            t = st.targets[0]
            v = st.values[0]
            if isinstance(t, IdentifierExpr) and isinstance(v, IdentifierExpr):
                alias_edges.append((t.name, v.name))
    # Fixpoint propagation
    instances = set(direct)
    changed = True
    while changed:
        changed = False
        for a, b in alias_edges:
            if b in instances and a not in instances:
                instances.add(a)
                changed = True
            if a in instances and b not in instances:
                # Also propagate reverse if needed for alias group (they are same object)
                # For Instance, alias is symmetric: if a aliases b and b is instance, then a is instance.
                # But we already handled b->a; for completeness, if a is instance and b is alias, b is also instance? Not necessarily, but for our purposes, treat alias group as same.
                pass
    return frozenset(instances)


def _collect_fresh_table_locals(stmts: list[Statement], declared_locals: set[str]) -> frozenset[str]:
    """Collect locals assigned exclusively from fresh table constructors `{...}`."""
    assigned_exprs: dict[str, list[Expr]] = {}

    def scan(block_stmts: list[Statement]) -> None:
        for st in block_stmts:
            if isinstance(st, LocalStmt):
                for ln, val in zip(st.names, st.values):
                    assigned_exprs.setdefault(ln.name, []).append(val)
            elif isinstance(st, AssignStmt):
                for idx, tgt in enumerate(st.targets):
                    if isinstance(tgt, IdentifierExpr) and idx < len(st.values):
                        assigned_exprs.setdefault(tgt.name, []).append(st.values[idx])
            elif isinstance(st, IfStmt):
                for cl in st.clauses:
                    scan(cl.body.statements)
                if st.else_body is not None:
                    scan(st.else_body.statements)
            elif isinstance(st, (WhileStmt, RepeatStmt, DoStmt, NumericForStmt, GenericForStmt)):
                scan(st.body.statements)

    scan(stmts)
    return frozenset(
        name
        for name, exprs in assigned_exprs.items()
        if name in declared_locals and exprs and all(isinstance(e, TableConstructorExpr) for e in exprs)
    )


def _stmt_writes_only(
    stmt: Statement,
    *,
    outer_locals: set[str] | None = None,
    pure_bases: frozenset[str] = _PURE_GLOBAL_BASES,
    pure_fns: frozenset[str] = frozenset(),
    immutable_aliases: frozenset[str] = frozenset(),
    pure_alloc_locals: frozenset[str] = frozenset(),
    pure_data_locals: frozenset[str] = frozenset(),
    roblox_instance_locals: frozenset[str] = frozenset(),
    fresh_table_locals: frozenset[str] = frozenset(),
) -> tuple[set[str], bool]:
    """Return `(written_outer_vars, is_pure)` checking all writes stay pure & non-escaping."""
    assigned: set[str] = set()
    if isinstance(stmt, LocalStmt):
        alloc_ok = len(stmt.names) == 1 and stmt.names[0].name in pure_alloc_locals
        for v in stmt.values:
            if not _is_pure_expr(
                v, pure_bases=pure_bases, pure_fns=pure_fns, pure_alloc_expr_ok=alloc_ok
            ):
                return set(), False
        for ln in stmt.names:
            assigned.add(ln.name)
        return assigned, True
    if isinstance(stmt, AssignStmt):
        alloc_ok = (
            len(stmt.targets) == 1
            and isinstance(stmt.targets[0], IdentifierExpr)
            and stmt.targets[0].name in pure_alloc_locals
        )
        for v in stmt.values:
            if not _is_pure_expr(
                v, pure_bases=pure_bases, pure_fns=pure_fns, pure_alloc_expr_ok=alloc_ok
            ):
                return set(), False
        for t in stmt.targets:
            if isinstance(t, IdentifierExpr):
                assigned.add(t.name)
            elif isinstance(t, (IndexExpr, MemberExpr)):
                base = t.base
                while isinstance(base, (IndexExpr, MemberExpr)):
                    base = base.base
                if isinstance(base, IdentifierExpr):
                    # Mutating a field of an env/stdlib alias, Roblox instance, or any
                    # non-fresh table (parameter, upvalue, global, or alias) has
                    # external side effects and must never be dropped as dead pure code.
                    if (
                        base.name in immutable_aliases
                        or base.name in roblox_instance_locals
                        or base.name not in fresh_table_locals
                    ):
                        return set(), False
                    assigned.add(base.name)
                else:
                    return set(), False
            else:
                return set(), False
        return assigned, True
    if isinstance(stmt, NumericForStmt):
        if not _is_pure_expr(stmt.start, pure_bases=pure_bases, pure_fns=pure_fns) or not _is_pure_expr(
            stmt.stop, pure_bases=pure_bases, pure_fns=pure_fns
        ):
            return set(), False
        if stmt.step is not None and not _is_pure_expr(stmt.step, pure_bases=pure_bases, pure_fns=pure_fns):
            return set(), False
        inner_locals: set[str] = {stmt.var.name}
        inner_fresh = set(fresh_table_locals)
        inner_assigned: set[str] = set()
        for bs in stmt.body.statements:
            a, ok = _stmt_writes_only(
                bs,
                outer_locals=(outer_locals | inner_locals if outer_locals is not None else None),
                pure_bases=pure_bases,
                pure_fns=pure_fns,
                immutable_aliases=immutable_aliases,
                pure_data_locals=pure_data_locals,
                roblox_instance_locals=roblox_instance_locals,
                fresh_table_locals=frozenset(inner_fresh),
            )
            if not ok:
                return set(), False
            if isinstance(bs, LocalStmt):
                for ln, val in zip(bs.names, bs.values):
                    inner_locals.add(ln.name)
                    if isinstance(val, TableConstructorExpr):
                        inner_fresh.add(ln.name)
                    else:
                        inner_fresh.discard(ln.name)
                for ln in bs.names[len(bs.values) :]:
                    inner_locals.add(ln.name)
                    inner_fresh.discard(ln.name)
            else:
                inner_assigned.update(a - inner_locals)
        return inner_assigned, True
    if isinstance(stmt, IfStmt):
        for cl in stmt.clauses:
            if not _is_pure_expr(cl.condition, pure_bases=pure_bases, pure_fns=pure_fns):
                return set(), False
            inner_locals = set()
            inner_fresh = set(fresh_table_locals)
            for bs in cl.body.statements:
                a, ok = _stmt_writes_only(
                    bs,
                    pure_bases=pure_bases,
                    pure_fns=pure_fns,
                    immutable_aliases=immutable_aliases,
                    pure_data_locals=pure_data_locals,
                    roblox_instance_locals=roblox_instance_locals,
                    fresh_table_locals=frozenset(inner_fresh),
                )
                if not ok:
                    return set(), False
                if isinstance(bs, LocalStmt):
                    for ln, val in zip(bs.names, bs.values):
                        inner_locals.add(ln.name)
                        if isinstance(val, TableConstructorExpr):
                            inner_fresh.add(ln.name)
                        else:
                            inner_fresh.discard(ln.name)
                    for ln in bs.names[len(bs.values) :]:
                        inner_locals.add(ln.name)
                        inner_fresh.discard(ln.name)
                else:
                    assigned.update(a - inner_locals)
        if stmt.else_body is not None:
            inner_locals = set()
            inner_fresh = set(fresh_table_locals)
            for bs in stmt.else_body.statements:
                a, ok = _stmt_writes_only(
                    bs,
                    pure_bases=pure_bases,
                    pure_fns=pure_fns,
                    immutable_aliases=immutable_aliases,
                    pure_data_locals=pure_data_locals,
                    roblox_instance_locals=roblox_instance_locals,
                    fresh_table_locals=frozenset(inner_fresh),
                )
                if not ok:
                    return set(), False
                if isinstance(bs, LocalStmt):
                    for ln, val in zip(bs.names, bs.values):
                        inner_locals.add(ln.name)
                        if isinstance(val, TableConstructorExpr):
                            inner_fresh.add(ln.name)
                        else:
                            inner_fresh.discard(ln.name)
                    for ln in bs.names[len(bs.values) :]:
                        inner_locals.add(ln.name)
                        inner_fresh.discard(ln.name)
                else:
                    assigned.update(a - inner_locals)
        return assigned, True
    return set(), False


def _collect_pure_env_aliases(
    stmts: list[Statement], declared_locals: set[str]
) -> tuple[frozenset[str], frozenset[str], frozenset[str], frozenset[str], frozenset[str]]:
    """Identify local aliases that hold pure env getters, env tables, stdlib bases, pure data, or unescaped pure metatable dispatchers. Returns (env_fns, env_tables, pure_bases, pure_alloc_locals, pure_data_locals)."""
    assigned_exprs: dict[str, list[Expr]] = {}
    mutated_tables: set[str] = set()

    def scan(block_stmts: list[Statement]) -> None:
        for st in block_stmts:
            if isinstance(st, LocalStmt):
                for ln, val in zip(st.names, st.values):
                    assigned_exprs.setdefault(ln.name, []).append(val)
            elif isinstance(st, AssignStmt):
                for idx, tgt in enumerate(st.targets):
                    if isinstance(tgt, IdentifierExpr) and idx < len(st.values):
                        assigned_exprs.setdefault(tgt.name, []).append(st.values[idx])
                    elif isinstance(tgt, (IndexExpr, MemberExpr)):
                        base = tgt.base
                        while isinstance(base, (IndexExpr, MemberExpr)):
                            base = base.base
                        if isinstance(base, IdentifierExpr):
                            mutated_tables.add(base.name)
            elif isinstance(st, IfStmt):
                for cl in st.clauses:
                    scan(cl.body.statements)
                if st.else_body is not None:
                    scan(st.else_body.statements)
            elif isinstance(st, (WhileStmt, RepeatStmt, DoStmt, NumericForStmt, GenericForStmt)):
                scan(st.body.statements)

    scan(stmts)

    env_fns = {
        name
        for name, exprs in assigned_exprs.items()
        if name in declared_locals and exprs and all(_is_env_thunk(e) for e in exprs)
    }

    def is_env_val(expr: Expr) -> bool:
        if isinstance(expr, IdentifierExpr) and expr.name == "_G":
            return True
        if isinstance(expr, CallExpr) and not expr.args and isinstance(expr.callee, IdentifierExpr):
            return expr.callee.name == "getfenv" or expr.callee.name in env_fns
        return False

    envs = {
        name
        for name, exprs in assigned_exprs.items()
        if name in declared_locals
        and name not in mutated_tables
        and exprs
        and all(is_env_val(e) for e in exprs)
    }

    def is_stdlib_alias(expr: Expr) -> bool:
        return (
            isinstance(expr, MemberExpr)
            and isinstance(expr.base, IdentifierExpr)
            and (expr.base.name in envs or expr.base.name == "_G")
            and expr.member in _PURE_GLOBAL_BASES
        )

    stdlib_aliases = {
        name
        for name, exprs in assigned_exprs.items()
        if name in declared_locals
        and name not in mutated_tables
        and exprs
        and all(is_stdlib_alias(e) for e in exprs)
    }

    # Fixpoint for unmutated local variables holding only non-callable literal/table data
    pure_data_locals: set[str] = set()
    changed_data = True
    while changed_data:
        changed_data = False
        frozen_pd = frozenset(pure_data_locals)
        for name, exprs in assigned_exprs.items():
            if (
                name in declared_locals
                and name not in mutated_tables
                and name not in pure_data_locals
                and exprs
                and all(_is_pure_data_expr(e, frozen_pd) for e in exprs)
            ):
                pure_data_locals.add(name)
                changed_data = True
    frozen_pd = frozenset(pure_data_locals)

    # Identify unescaped pure `setmetatable({}, {__call = self_contained_fn})` local dispatchers
    cand_mt_dispatchers = {
        name
        for name, exprs in assigned_exprs.items()
        if name in declared_locals
        and name not in mutated_tables
        and len(exprs) == 1
        and _is_pure_metatable_dispatcher_init(exprs[0])
    }
    pure_mt_dispatchers: set[str] = set()
    if cand_mt_dispatchers:
        # Build parent map to check every occurrence of `name` is strictly a safe CallExpr callee
        non_callee_or_impure_call: set[str] = set()

        def check_uses(node: Any, parent: Any = None, field_name: str = "") -> None:
            if isinstance(node, IdentifierExpr) and node.name in cand_mt_dispatchers:
                is_def_lhs = (
                    (isinstance(parent, LocalName) and node.name == parent.name)
                    or (isinstance(parent, AssignStmt) and field_name == "targets")
                )
                is_safe_callee = (
                    isinstance(parent, CallExpr)
                    and field_name == "callee"
                    and all(_is_pure_data_expr(arg, frozen_pd) for arg in parent.args)
                )
                if not is_def_lhs and not is_safe_callee:
                    non_callee_or_impure_call.add(node.name)
                return
            if isinstance(node, list):
                for item in node:
                    check_uses(item, parent, field_name)
                return
            if hasattr(node, "__dataclass_fields__"):
                for fn in node.__dataclass_fields__:
                    if fn == "span":
                        continue
                    val = getattr(node, fn)
                    if val is not None:
                        check_uses(val, node, fn)

        check_uses(stmts)
        pure_mt_dispatchers = cand_mt_dispatchers - non_callee_or_impure_call

    return (
        frozenset(env_fns | pure_mt_dispatchers),
        frozenset(envs),
        frozenset(_PURE_GLOBAL_BASES | stdlib_aliases),
        frozenset(pure_mt_dispatchers),
        frozenset(pure_data_locals),
    )


def _eliminate_dead_block_locals(
    stmts: list[Statement],
    *,
    pure_bases: frozenset[str] = _PURE_GLOBAL_BASES,
    pure_fns: frozenset[str] = frozenset(),
) -> tuple[list[Statement], int]:
    """Recursively eliminate dead pure `local _t = ...` statements inside nested blocks."""
    removed = 0
    for st in stmts:
        if isinstance(st, IfStmt):
            for cl in st.clauses:
                cl.body.statements, r = _eliminate_dead_block_locals(
                    cl.body.statements, pure_bases=pure_bases, pure_fns=pure_fns
                )
                removed += r
            if st.else_body is not None:
                st.else_body.statements, r = _eliminate_dead_block_locals(
                    st.else_body.statements, pure_bases=pure_bases, pure_fns=pure_fns
                )
                removed += r
        elif isinstance(st, (WhileStmt, RepeatStmt, DoStmt, NumericForStmt, GenericForStmt)):
            st.body.statements, r = _eliminate_dead_block_locals(
                st.body.statements, pure_bases=pure_bases, pure_fns=pure_fns
            )
            removed += r

    cur = list(stmts)
    while True:
        changed = False
        candidates = {
            idx for idx, st in enumerate(cur)
            if isinstance(st, LocalStmt) and all(
                _is_pure_expr(v, pure_bases=pure_bases, pure_fns=pure_fns)
                for v in st.values
            )
        }
        if not candidates:
            break
        need_reads = any(cur[idx].values for idx in candidates)
        need_refs = any(not cur[idx].values for idx in candidates)
        # Compute lexical suffix liveness once per round, not once for every
        # local declaration. A local binds subsequent reads, but not its RHS.
        # This mirrors _collect_free_reads(tail) including shadowed locals.
        later_reads_at: dict[int, set[str]] = {}
        later_refs_at: dict[int, set[str]] = {}
        reads: set[str] = set()
        refs: set[str] = set()
        for idx in range(len(cur) - 1, min(candidates) - 1, -1):
            statement = cur[idx]
            if isinstance(statement, LocalStmt):
                if idx in candidates:
                    later_reads_at[idx] = set(reads)
                    later_refs_at[idx] = set(refs)
                reads.difference_update(ln.name for ln in statement.names)
            if need_reads:
                reads.update(_collect_free_reads([statement]))
            if need_refs:
                refs.update(_collect_id_names(statement))
        out: list[Statement] = []
        for idx, st in enumerate(cur):
            if idx in candidates:
                decl_names = {ln.name for ln in st.names}
                if not st.values:
                    # Keep bare declarations still referenced (read or assigned) downstream.
                    later_refs = later_refs_at[idx]
                    if not (decl_names & later_refs):
                        removed += 1
                        changed = True
                        continue
                else:
                    later_reads = later_reads_at[idx]
                    if not (decl_names & later_reads):
                        removed += 1
                        changed = True
                        continue
            out.append(st)
        cur = out
        if not changed:
            break
    return cur, removed


def _eliminate_dead_pure_trees(stmts: list[Statement]) -> tuple[list[Statement], int]:
    removed = 0
    cur = list(stmts)
    top_declared = {ln.name for st in cur if isinstance(st, LocalStmt) for ln in st.names}
    env_fns, env_tables, pure_bases, pure_alloc_locals, pure_data_locals = _collect_pure_env_aliases(cur, top_declared)
    immutable_aliases = env_tables | pure_bases
    # First clean dead block-locals only INSIDE nested child statements (loops/ifs),
    # keeping top-level local declarations intact so the fixpoint loop knows which
    # variables assigned inside branches (like `_r18 = nil`) are locals vs globals.
    for st in cur:
        if isinstance(st, IfStmt):
            for cl in st.clauses:
                cl.body.statements, r = _eliminate_dead_block_locals(
                    cl.body.statements, pure_bases=pure_bases, pure_fns=env_fns
                )
                removed += r
            if st.else_body is not None:
                st.else_body.statements, r = _eliminate_dead_block_locals(
                    st.else_body.statements, pure_bases=pure_bases, pure_fns=env_fns
                )
                removed += r
        elif isinstance(st, (WhileStmt, RepeatStmt, DoStmt, NumericForStmt, GenericForStmt)):
            st.body.statements, r = _eliminate_dead_block_locals(
                st.body.statements, pure_bases=pure_bases, pure_fns=env_fns
            )
            removed += r

    while True:
        n = len(cur)
        declared_locals: set[str] = set()
        for st in cur:
            if isinstance(st, LocalStmt):
                for ln in st.names:
                    declared_locals.add(ln.name)

        env_fns, env_tables, pure_bases, pure_alloc_locals, pure_data_locals = _collect_pure_env_aliases(cur, declared_locals)
        immutable_aliases = env_tables | pure_bases
        roblox_instances = _collect_roblox_instance_locals(cur, declared_locals)
        fresh_table_locals = _collect_fresh_table_locals(cur, declared_locals)

        writes_at: list[set[str]] = []
        pure_at: list[bool] = []
        reads_at: list[set[str]] = []
        free_refs_at: list[set[str]] = []
        for st in cur:
            w, ok = _stmt_writes_only(
                st,
                pure_bases=pure_bases,
                pure_fns=env_fns,
                immutable_aliases=immutable_aliases,
                pure_alloc_locals=pure_alloc_locals,
                pure_data_locals=pure_data_locals,
                roblox_instance_locals=roblox_instances,
                fresh_table_locals=fresh_table_locals,
            )
            # Only treat writes to function-local variables as eliminable (never globals)
            if ok and w and not (w <= declared_locals):
                ok = False
            # Any Index write whose base aliases an outer upvalue (not declared
            # in this function) mutates outer state and must be preserved. This
            # handles callback closures like `local v4=v24; v4.Text="Result: "` where
            # v24 is an upvalue Instance from the outer UI builder. Without this,
            # the Result assignment is incorrectly considered dead (v4 never read).
            if ok and isinstance(st, AssignStmt) and len(st.targets) == 1:
                tgt = st.targets[0]
                if isinstance(tgt, (IndexExpr, MemberExpr)):
                    base = tgt.base
                    while isinstance(base, (IndexExpr, MemberExpr)):
                        base = base.base
                    if isinstance(base, IdentifierExpr) and base.name in declared_locals:
                        # Check if base's alias group contains an external var
                        # (we will compute alias groups below, but do a quick
                        # check here by scanning for `local alias = external`)
                        for s2 in cur:
                            if isinstance(s2, LocalStmt) and len(s2.names) == 1 and len(s2.values) == 1:
                                if s2.names[0].name == base.name and isinstance(s2.values[0], IdentifierExpr):
                                    if s2.values[0].name not in declared_locals:
                                        ok = False
                                        break
            writes_at.append(w)
            pure_at.append(ok)
            reads_at.append(_collect_free_reads(st))
            free_refs_at.append(_collect_free_reads(st, include_target_writes=True))

        # Build alias groups for Index-write liveness: `local v2 = v1` means
        # `v2` and `v1` are aliases to the same object. A write `v2[k] = v`
        # should be considered live if *any* alias of `v2` is live, not just `v2`
        # itself. Without this, Roblox pattern `local v2=v1; v2.Name="X"` is
        # incorrectly eliminated because `v2` is never read after, even though
        # `v1` (ScreenGui) is live via later Parent link.
        alias_parent: dict[str, str] = {}

        def _find(x: str) -> str:
            while alias_parent.get(x, x) != x:
                # path compression
                alias_parent[x] = alias_parent.get(alias_parent[x], alias_parent[x])
                x = alias_parent[x]
            return x

        def _union(a: str, b: str) -> None:
            ra, rb = _find(a), _find(b)
            if ra != rb:
                alias_parent[rb] = ra

        for st in cur:
            if isinstance(st, LocalStmt) and len(st.names) == 1 and len(st.values) == 1:
                v = st.values[0]
                if isinstance(v, IdentifierExpr):
                    alias_parent.setdefault(st.names[0].name, st.names[0].name)
                    alias_parent.setdefault(v.name, v.name)
                    _union(st.names[0].name, v.name)
            elif isinstance(st, AssignStmt) and len(st.targets) == 1 and len(st.values) == 1:
                t = st.targets[0]
                v = st.values[0]
                if isinstance(t, IdentifierExpr) and isinstance(v, IdentifierExpr):
                    alias_parent.setdefault(t.name, t.name)
                    alias_parent.setdefault(v.name, v.name)
                    _union(t.name, v.name)

        # Expand alias groups
        alias_groups: dict[str, set[str]] = {}
        for name in list(alias_parent.keys()) + list(declared_locals):
            alias_parent.setdefault(name, name)
            root = _find(name)
            alias_groups.setdefault(root, set()).add(name)
        # Map each var to its full alias set
        var_to_aliases: dict[str, set[str]] = {}
        for group in alias_groups.values():
            for var in group:
                var_to_aliases[var] = group

        def _aliases_of(vars_set: set[str]) -> set[str]:
            out: set[str] = set()
            for v in vars_set:
                out.update(var_to_aliases.get(v, {v}))
            return out

        live_vars: set[str] = set()
        for i in range(n):
            if not pure_at[i]:
                live_vars.update(free_refs_at[i])
        # Seed live_vars with aliases of impure reads
        live_vars = _aliases_of(live_vars)

        changed = True
        while changed:
            changed = False
            for i in range(n):
                # Check liveness via alias expansion for Index writes
                writes_alias_expanded = _aliases_of(writes_at[i])
                if pure_at[i] and (writes_alias_expanded & live_vars):
                    new_reads = reads_at[i] - live_vars
                    if new_reads:
                        live_vars.update(_aliases_of(new_reads))
                        changed = True

        dead_indices = {
            i for i in range(n) if pure_at[i] and writes_at[i] and not (_aliases_of(writes_at[i]) & live_vars)
        }
        if not dead_indices:
            break
        cur = [st for i, st in enumerate(cur) if i not in dead_indices]
        removed += len(dead_indices)

    # Also trim unreferenced names out of multi-name uninitialized `local a, b, c` declarations
    trimmed: list[Statement] = []
    for idx, st in enumerate(cur):
        if isinstance(st, LocalStmt) and not st.values:
            later_refs = _collect_id_names(cur[idx + 1 :])
            kept_names = [ln for ln in st.names if ln.name in later_refs]
            if len(kept_names) != len(st.names):
                removed += len(st.names) - len(kept_names)
                if not kept_names:
                    continue
                trimmed.append(LocalStmt(names=kept_names, values=[]))
                continue
        trimmed.append(st)
    cur = trimmed

    cur, r_top = _eliminate_dead_block_locals(cur)
    removed += r_top
    return cur, removed


def _inline_top_locals(stmts: list[Statement]) -> list[Statement]:
    """Turn trailing `local x` + first top-level or single-block `x = expr` back into `local x = expr`."""
    if not stmts or not isinstance(stmts[0], LocalStmt) or stmts[0].values:
        return stmts
    hoist_names = [ln.name for ln in stmts[0].names]
    hoist_set = set(hoist_names)
    body = list(stmts[1:])
    first_assign_idx: dict[str, int] = {}
    read_before_assign: set[str] = set()
    assigned_so_far: set[str] = set()

    for idx, st in enumerate(body):
        if isinstance(st, AssignStmt) and len(st.targets) == 1 and isinstance(st.targets[0], IdentifierExpr) and len(st.values) == 1:
            tname = st.targets[0].name
            reads = _collect_free_reads(st.values[0])
            for r in reads & hoist_set:
                if r not in assigned_so_far:
                    read_before_assign.add(r)
            if tname in hoist_set and tname not in assigned_so_far and tname not in read_before_assign:
                first_assign_idx[tname] = idx
                assigned_so_far.add(tname)
                continue
        for r in _collect_free_reads(st) & hoist_set:
            if r not in assigned_so_far:
                read_before_assign.add(r)

    inlined: set[str] = set(first_assign_idx.keys())
    new_body: list[Statement] = []
    idx_to_name = {idx: name for name, idx in first_assign_idx.items()}
    for idx, st in enumerate(body):
        if idx in idx_to_name and isinstance(st, AssignStmt):
            new_body.append(LocalStmt(names=[LocalName(name=idx_to_name[idx])], values=st.values))
        else:
            new_body.append(st)

    # For any remaining hoisted name, if all references occur inside ONE single loop/do/if block
    # and its first statement inside that block assigns to it, inline `local x = expr` inside that block.
    rem_names = [ln for ln in stmts[0].names if ln.name not in inlined]
    still_needed: list[LocalName] = []
    for ln in rem_names:
        vname = ln.name
        user_idxs = [i for i, st in enumerate(new_body) if vname in _collect_id_names(st)]
        if len(user_idxs) == 1:
            blk_stmt = new_body[user_idxs[0]]
            inner_list: list[Statement] | None = None
            header_refs: set[str] = set()
            if isinstance(blk_stmt, NumericForStmt):
                inner_list = blk_stmt.body.statements
                header_refs = _collect_id_names([blk_stmt.start, blk_stmt.stop, blk_stmt.step]) | {blk_stmt.var.name}
            elif isinstance(blk_stmt, GenericForStmt):
                inner_list = blk_stmt.body.statements
                header_refs = _collect_id_names(blk_stmt.iterators) | {v.name for v in blk_stmt.vars}
            elif isinstance(blk_stmt, WhileStmt):
                inner_list = blk_stmt.body.statements
                header_refs = _collect_id_names(blk_stmt.condition)
            elif isinstance(blk_stmt, RepeatStmt):
                inner_list = blk_stmt.body.statements
                header_refs = _collect_id_names(blk_stmt.condition)
            elif isinstance(blk_stmt, DoStmt):
                inner_list = blk_stmt.body.statements
            if inner_list and vname not in header_refs:
                first_idx = next(
                    (idx for idx, sub_st in enumerate(inner_list) if vname in _collect_id_names(sub_st)),
                    None,
                )
                if first_idx is not None:
                    cand_st = inner_list[first_idx]
                    if (
                        isinstance(cand_st, AssignStmt)
                        and len(cand_st.targets) == 1
                        and isinstance(cand_st.targets[0], IdentifierExpr)
                        and cand_st.targets[0].name == vname
                        and len(cand_st.values) == 1
                        and vname not in _collect_free_reads(cand_st.values[0])
                    ):
                        inner_list[first_idx] = LocalStmt(
                            names=[LocalName(name=vname)], values=cand_st.values
                        )
                        continue
        still_needed.append(ln)

    if still_needed:
        return [LocalStmt(names=still_needed, values=[])] + new_body
    return new_body


def _stmt_writes_or_declares_var(stmts: list[Statement], var_name: str) -> bool:
    """Return True if any statement in `stmts` assigns to or declares `var_name`."""
    for node in _walk(stmts):
        if isinstance(node, AssignStmt):
            for tgt in node.targets:
                if isinstance(tgt, IdentifierExpr) and tgt.name == var_name:
                    return True
        elif type(node).__name__ == "CompoundAssignStmt":
            tgt = getattr(node, "target", None)
            if isinstance(tgt, IdentifierExpr) and tgt.name == var_name:
                return True
        elif isinstance(node, LocalName) and node.name == var_name:
            return True
        elif isinstance(node, NumericForStmt) and node.var.name == var_name:
            return True
        elif isinstance(node, GenericForStmt) and any(v.name == var_name for v in node.vars):
            return True
    return False


def _find_ident_uses(node: Any, var_name: str) -> tuple[list[IdentifierExpr], bool]:
    """Collect `IdentifierExpr(var_name)` read/base nodes and whether any lies inside a nested FunctionBody."""
    found: list[IdentifierExpr] = []
    in_closure = False

    def visit(cur: Any, inside_fn: bool) -> None:
        nonlocal in_closure
        if cur is None:
            return
        if isinstance(cur, IdentifierExpr):
            if cur.name == var_name:
                found.append(cur)
                if inside_fn:
                    in_closure = True
            return
        if isinstance(cur, FunctionBody):
            if any(p.name == var_name for p in cur.params):
                return
            visit(cur.body.statements, True)
            return
        if isinstance(cur, TableField):
            if cur.key is not None and not cur.is_name_key:
                visit(cur.key, inside_fn)
            visit(cur.value, inside_fn)
            return
        if isinstance(cur, list):
            for item in cur:
                visit(item, inside_fn)
            return
        if hasattr(cur, "__dataclass_fields__"):
            for fn in cur.__dataclass_fields__:
                if fn == "span":
                    continue
                val = getattr(cur, fn)
                if val is not None:
                    visit(val, inside_fn)

    visit(node, False)
    return found, in_closure


def _collect_upvalue_vars(stmts: list[Statement], outer_locals: frozenset[str]) -> frozenset[str]:
    upvals: set[str] = set()
    for node in _walk(stmts):
        if isinstance(node, FunctionBody):
            params = frozenset(p.name for p in node.params)
            upvals.update(
                _collect_free_reads(node.body.statements, params, include_target_writes=True)
                & outer_locals
            )
    return frozenset(upvals)


def _inline_single_use_local_aliases(
    stmts: list[Statement],
    known_locals: frozenset[str] = frozenset(),
    upvalue_vars: frozenset[str] | None = None,
) -> list[Statement]:
    """Fold single-use `local tmp = orig` aliases where neither `tmp` nor local `orig` is reassigned."""
    all_decls = set(known_locals)
    for node in _walk(stmts):
        if isinstance(node, LocalName):
            all_decls.add(node.name)
        elif isinstance(node, NumericForStmt):
            all_decls.add(node.var.name)
        elif isinstance(node, GenericForStmt):
            all_decls.update(v.name for v in node.vars)
    if upvalue_vars is None:
        upvalue_vars = _collect_upvalue_vars(stmts, frozenset(all_decls))

    cur = list(stmts)
    # Recurse into child blocks/closures first
    scope_so_far = set(known_locals)
    for st in cur:
        if isinstance(st, LocalStmt):
            for val in st.values:
                for node in _walk(val, stop_at_functions=True):
                    if isinstance(node, FunctionBody):
                        fn_known = frozenset(scope_so_far) | frozenset(p.name for p in node.params)
                        node.body.statements = _inline_single_use_local_aliases(
                            node.body.statements, fn_known
                        )
            scope_so_far.update(ln.name for ln in st.names)
        elif isinstance(st, IfStmt):
            for cl in st.clauses:
                cl.body.statements = _inline_single_use_local_aliases(
                    cl.body.statements, frozenset(scope_so_far), upvalue_vars
                )
            if st.else_body is not None:
                st.else_body.statements = _inline_single_use_local_aliases(
                    st.else_body.statements, frozenset(scope_so_far), upvalue_vars
                )
        elif isinstance(st, NumericForStmt):
            st.body.statements = _inline_single_use_local_aliases(
                st.body.statements, frozenset(scope_so_far | {st.var.name}), upvalue_vars
            )
        elif isinstance(st, GenericForStmt):
            st.body.statements = _inline_single_use_local_aliases(
                st.body.statements, frozenset(scope_so_far | {v.name for v in st.vars}), upvalue_vars
            )
        elif isinstance(st, (WhileStmt, RepeatStmt, DoStmt)):
            st.body.statements = _inline_single_use_local_aliases(
                st.body.statements, frozenset(scope_so_far), upvalue_vars
            )
        else:
            for node in _walk(st, stop_at_functions=True):
                if isinstance(node, FunctionBody):
                    fn_known = frozenset(scope_so_far) | frozenset(p.name for p in node.params)
                    node.body.statements = _inline_single_use_local_aliases(
                        node.body.statements, fn_known
                    )

    while True:
        changed = False
        scope_locals = set(known_locals)
        # One write/declaration index replaces two full suffix AST walks per
        # candidate. Rebuild after a rewrite so node mutations never go stale.
        last_write: dict[str, int] = {}
        for write_idx, statement in enumerate(cur):
            for node in _walk(statement):
                if isinstance(node, AssignStmt):
                    for target in node.targets:
                        if isinstance(target, IdentifierExpr):
                            last_write[target.name] = write_idx
                elif type(node).__name__ == "CompoundAssignStmt":
                    target = getattr(node, "target", None)
                    if isinstance(target, IdentifierExpr):
                        last_write[target.name] = write_idx
                elif isinstance(node, LocalName):
                    last_write[node.name] = write_idx
                elif isinstance(node, NumericForStmt):
                    last_write[node.var.name] = write_idx
                elif isinstance(node, GenericForStmt):
                    for var in node.vars:
                        last_write[var.name] = write_idx
        for idx, st in enumerate(cur):
            if (
                isinstance(st, LocalStmt)
                and len(st.names) == 1
                and len(st.values) == 1
                and isinstance(st.values[0], IdentifierExpr)
            ):
                alias = st.names[0].name
                orig = st.values[0].name
                if (
                    alias != orig
                    and orig in scope_locals
                    and orig not in upvalue_vars
                    and last_write.get(alias, -1) <= idx
                    and last_write.get(orig, -1) <= idx
                ):
                    uses, in_closure = _find_ident_uses(cur[idx + 1 :], alias)
                    if len(uses) == 1 and not in_closure:
                        uses[0].name = orig
                        cur.pop(idx)
                        changed = True
                        break
            if isinstance(st, LocalStmt):
                scope_locals.update(ln.name for ln in st.names)
        if not changed:
            break
    return cur


def _finalize_lifted_statements(
    stmts: list[Statement],
    *,
    strip_decoys: bool = True,
) -> tuple[list[Statement], int]:
    """Run decoy/dead-pure-tree elimination, top-local inlining, and alias folding."""
    decoy_removed = 0
    if strip_decoys:
        stmts, decoy_removed = _eliminate_dead_pure_trees(stmts)

    for st in stmts:
        for sub in _walk(st):
            if isinstance(sub, FunctionBody):
                sub.body.statements, d = _eliminate_dead_pure_trees(sub.body.statements)
                decoy_removed += d

    stmts = _inline_top_locals(stmts)
    stmts = _inline_single_use_local_aliases(stmts)
    if stmts and isinstance(stmts[-1], ReturnStmt) and not stmts[-1].values:
        # Drop bare trailing `return` synthesized at end of top-level Lua chunks
        stmts.pop()
    return stmts, decoy_removed


def lift_nerix_vm_parts(
    vm_data: ExtractedNerixVM,
    *,
    strip_selftest: bool = True,
    strip_decoys: bool = True,
    extract_anti_tamper: bool = False,
) -> tuple[Chunk, Chunk | None, list[Statement], dict[str, Any]]:
    """Lift decoded Nerix VM prototypes and optionally isolate standalone anti-tamper AST."""
    if not vm_data.protos:
        return Chunk(body=Block()), None, [], {"protos_lifted": 0}

    from deobfuscation.nerix.anti_tamper import (
        detach_sealed_vm_callbacks, extract_nerix_anti_tamper_stmts,
    )

    cache: dict[tuple[int, tuple[str, ...]], FunctionBody] = {}
    top_proto = vm_data.protos[0]
    top_lifter = _ProtoLifter(vm_data, top_proto, [], cache)
    top_body = top_lifter.lift()

    raw_stmts = list(top_body.body.statements)
    # Resolve lifted temporaries before recognizing the sealed-suite handshake.
    # Otherwise its callee is still a register temporary, not the global key.
    if vm_data.inner_source:
        raw_stmts, _ = _finalize_lifted_statements(raw_stmts, strip_decoys=strip_decoys)
    at_stmts = extract_nerix_anti_tamper_stmts(raw_stmts)

    anti_tamper_chunk: Chunk | None = None
    if extract_anti_tamper and at_stmts:
        cleaned_at, _ = _finalize_lifted_statements(
            detach_sealed_vm_callbacks([clone_ast(st) for st in at_stmts]),
            strip_decoys=strip_decoys,
        )
        anti_tamper_chunk = Chunk(body=Block(statements=cleaned_at))

    stmts = raw_stmts
    notes: list[str] = []
    if strip_selftest:
        stmts, st_notes = _strip_nerix_prologue_and_selftest(stmts)
        notes.extend(st_notes)

    stmts, decoy_removed = _finalize_lifted_statements(stmts, strip_decoys=strip_decoys)

    meta = {
        "protos_total": len(vm_data.protos),
        "closures_lifted": 1 + len(cache),
        "notes": notes,
        "dead_pure_trees_removed": decoy_removed,
        "selftest_detected": bool(at_stmts),
    }
    return Chunk(body=Block(statements=stmts)), anti_tamper_chunk, at_stmts, meta


def lift_nerix_vm(
    vm_data: ExtractedNerixVM,
    *,
    strip_selftest: bool = True,
    strip_decoys: bool = True,
) -> tuple[Chunk, dict[str, Any]]:
    """Lift decoded Nerix VM prototypes into a clean Lua/Luau AST Chunk."""
    chunk, _at_chunk, _at_stmts, meta = lift_nerix_vm_parts(
        vm_data,
        strip_selftest=strip_selftest,
        strip_decoys=strip_decoys,
        extract_anti_tamper=False,
    )
    return chunk, meta
