"""AST-based NerixLua V1 VM opcode handler slicer and semantic classifier.

Slices away opaque dead anti-tamper / decoy / watchdog branches inside Nerix V1
handler ASTs (preserving only reachable semantic paths), canonicalizes discovered
VM field names (`STK`, `SP`, `LOC`, `UPV`, `INSN`, `PC`, `PROTO`, `MRET`,
`NMRET`, `RETVAL`, `RETCNT`, `JMPTBL`, `PRNG`, `KDEC`, `GLOBALS`, `PROTOS`,
`MAKE_CLOSURE`), expands read-only local aliases, splits superoperators, and
classifies every handler into a canonical `HandlerSpec`.
"""

from __future__ import annotations

from dataclasses import dataclass
import re
from typing import Any

from config.settings import EngineSettings
from core.ast.nodes import (
    AssignStmt,
    BinaryExpr,
    Block,
    BooleanLiteral,
    CallExpr,
    CallStmt,
    DoStmt,
    EmptyStmt,
    Expr,
    FunctionBody,
    FunctionExpr,
    GenericForStmt,
    IdentifierExpr,
    IfStmt,
    IndexExpr,
    LocalStmt,
    MemberExpr,
    NilLiteral,
    NumberLiteral,
    NumericForStmt,
    ParenExpr,
    RepeatStmt,
    ReturnStmt,
    Statement,
    StringLiteral,
    TableConstructorExpr,
    UnaryExpr,
    WhileStmt,
)
from formatter.generator import SourceGenerator

_FMT_GEN = SourceGenerator(EngineSettings())

_BIT32_BINARY_OPS = ("band", "bor", "bxor", "lshift", "rshift", "arshift")
_STD_BINOPS = ("==", "~=", "<=", ">=", "<", ">", "..", "//", "+", "-", "*", "/", "%", "^")


def _fmt_node(node: Any) -> str:
    """Format any AST node (`Block`, `FunctionBody`, `Statement`, or `Expr`) to Lua text."""
    if isinstance(node, FunctionBody):
        node = node.body
    if isinstance(node, Block):
        lines = _FMT_GEN._emit_block_lines(node, 0)  # noqa: SLF001
        return "\n".join(lines)
    if isinstance(node, Statement):
        lines = _FMT_GEN._emit_block_lines(Block(statements=[node]), 0)  # noqa: SLF001
        return "\n".join(lines)
    if isinstance(node, Expr):
        return _FMT_GEN._emit_expr(node)  # noqa: SLF001
    return str(node)


@dataclass(frozen=True, slots=True)
class BitpackField:
    """Unpacking spec for a virtual sub-op slot extracted from a bitpacked INSN word."""

    slot: int       # 101, 102, ...
    insn_slot: int  # 2, 3, or 4
    mul: int
    add: int
    xor_mod: int
    divisor: int
    mod: int


@dataclass(frozen=True, slots=True)
class VMFieldSchema:
    """Discovered VM field / variable mapping extracted dynamically per sample."""

    state_param: str
    stack: str
    sp: str
    locals: str
    upvals: str
    insn: str
    pc: str
    proto: str
    mret: str
    mret_count: str
    kblob: str
    pi: str
    kcache: str
    ret_var: str
    ret_count_var: str
    kdec_fn: str
    prng_fn: str
    jmp_tbl: str
    protos_tbl: str
    globals_var: str
    closure_fn: str = ""
    string_map: dict[tuple[Any, ...], str] | None = None
    token_fn: str = ""
    q_field: str = ""
    ki_field: str = ""
    kwords_field: str = ""
    kpool_expr: str = ""
    vararg_tbl: str = ""
    vararg_cnt: str = ""
    boot_upv: str = ""


@dataclass(frozen=True, slots=True)
class HandlerSpec:
    """Classified semantic specification of a single VM handler slot."""

    hid: int
    kind: str
    mode: str  # "STK" | "REG" | "SHARED" | "SUPEROP" | "UNKNOWN"
    op: str | None = None
    bool_val: bool | None = None
    jump_slot: int | None = None
    alt_jump_slot: int | None = None
    k_slot: int | None = None
    left_slot: int = 3
    right_slot: int = 4
    src_slot: int | None = None
    dst_slot: int | None = None
    swap_operands: bool = False
    sub_ops: tuple[HandlerSpec, ...] = ()
    bitpack_fields: tuple[BitpackField, ...] = ()
    canonical_src: str = ""


def fold_const_arith(node: Any) -> Any:
    """Fold pure integer arithmetic expressions (`(a - b) // c`, `-x`, etc.) without mutating input."""
    if isinstance(node, list):
        return [fold_const_arith(x) for x in node]
    if not hasattr(node, "__dataclass_fields__"):
        return node
    if isinstance(node, ParenExpr):
        inner = fold_const_arith(node.expr)
        return inner if isinstance(inner, NumberLiteral) else ParenExpr(expr=inner)
    if isinstance(node, UnaryExpr):
        operand = fold_const_arith(node.operand)
        if node.op == "-" and isinstance(operand, NumberLiteral) and type(operand.value) is int:
            v = -operand.value
            return NumberLiteral(value=v, raw=str(v))
        return UnaryExpr(op=node.op, operand=operand)
    if isinstance(node, BinaryExpr):
        left = fold_const_arith(node.left)
        right = fold_const_arith(node.right)
        if (
            isinstance(left, NumberLiteral)
            and isinstance(right, NumberLiteral)
            and type(left.value) is int
            and type(right.value) is int
        ):
            lv, rv = left.value, right.value
            v: int | None = None
            if node.op == "+":
                v = lv + rv
            elif node.op == "-":
                v = lv - rv
            elif node.op == "*":
                v = lv * rv
            elif node.op == "//" and rv != 0:
                v = lv // rv
            elif node.op == "%" and rv != 0:
                v = lv % rv
            if v is not None:
                return NumberLiteral(value=v, raw=str(v))
        return BinaryExpr(op=node.op, left=left, right=right)
    kwargs = {
        fname: fold_const_arith(getattr(node, fname))
        for fname in node.__dataclass_fields__
        if fname != "span"
    }
    return type(node)(**kwargs)


def _extract_cff_mod_offset(expr: Expr, lhs_name: str | None = None) -> tuple[str, int, int] | None:
    """Match `(var + offset) % M` or `(var - offset) % M` and return `(var, signed_offset, M)`."""
    if isinstance(expr, ParenExpr):
        return _extract_cff_mod_offset(expr.expr, lhs_name)
    if not (isinstance(expr, BinaryExpr) and expr.op == "%" and isinstance(expr.right, NumberLiteral) and type(expr.right.value) is int):
        return None
    mod_val = expr.right.value
    if mod_val <= 1:
        return None
    inner = expr.left
    while isinstance(inner, ParenExpr):
        inner = inner.expr
    if not (isinstance(inner, BinaryExpr) and inner.op in ("+", "-")):
        return None
    if not isinstance(inner.left, IdentifierExpr):
        return None
    if lhs_name is not None and inner.left.name != lhs_name:
        return None
    if not (isinstance(inner.right, NumberLiteral) and type(inner.right.value) is int):
        return None
    off = inner.right.value if inner.op == "+" else -inner.right.value
    return inner.left.name, off, mod_val


def _unflatten_cff_stmts(stmts: list[Statement]) -> list[Statement]:
    """Reconstruct straight-line statements from Nerix modular CFF `while`/`repeat` dispatchers."""
    stmts = _unflatten_polynomial_cff(stmts)
    if len(stmts) < 4:
        return stmts
    out: list[Statement] = []
    i = 0
    n = len(stmts)
    while i < n:
        if i + 3 < n:
            s_base, s_cur, s_end, s_loop = stmts[i], stmts[i + 1], stmts[i + 2], stmts[i + 3]
            if (
                isinstance(s_base, LocalStmt) and len(s_base.names) == 1 and len(s_base.values) == 1
                and isinstance(s_cur, LocalStmt) and len(s_cur.names) == 1 and len(s_cur.values) == 1
                and isinstance(s_end, LocalStmt) and len(s_end.names) == 1 and len(s_end.values) == 1
                and isinstance(s_loop, (WhileStmt, RepeatStmt))
            ):
                base_v = s_base.names[0].name
                cur_v = s_cur.names[0].name
                end_v = s_end.names[0].name
                m_init = _extract_cff_mod_offset(s_cur.values[0], base_v)
                m_end = _extract_cff_mod_offset(s_end.values[0], base_v)
                cond = s_loop.condition
                while isinstance(cond, ParenExpr):
                    cond = cond.expr
                want_op = "~=" if isinstance(s_loop, WhileStmt) else "=="
                cond_ok = (
                    isinstance(cond, BinaryExpr)
                    and cond.op == want_op
                    and isinstance(cond.left, IdentifierExpr)
                    and isinstance(cond.right, IdentifierExpr)
                    and {cond.left.name, cond.right.name} == {cur_v, end_v}
                )
                body_stmts = s_loop.body.statements
                if (
                    m_init is not None
                    and m_end is not None
                    and m_init[2] == m_end[2]
                    and cond_ok
                    and len(body_stmts) == 2
                    and isinstance(body_stmts[0], LocalStmt)
                    and len(body_stmts[0].names) == 1
                    and len(body_stmts[0].values) == 1
                    and isinstance(body_stmts[1], IfStmt)
                ):
                    mod_val = m_init[2]
                    sw_name = body_stmts[0].names[0].name
                    sw_expr = body_stmts[0].values[0]
                    while isinstance(sw_expr, ParenExpr):
                        sw_expr = sw_expr.expr
                    sw_ok = (
                        isinstance(sw_expr, BinaryExpr)
                        and sw_expr.op == "%"
                        and isinstance(sw_expr.right, NumberLiteral)
                        and sw_expr.right.value == mod_val
                    )
                    if sw_ok:
                        sw_sub = sw_expr.left
                        while isinstance(sw_sub, ParenExpr):
                            sw_sub = sw_sub.expr
                        sw_ok = (
                            isinstance(sw_sub, BinaryExpr)
                            and sw_sub.op == "-"
                            and isinstance(sw_sub.left, IdentifierExpr)
                            and sw_sub.left.name == cur_v
                            and isinstance(sw_sub.right, IdentifierExpr)
                            and sw_sub.right.name == base_v
                        )
                    if sw_ok:
                        if_stmt: IfStmt = body_stmts[1]
                        cases: dict[int, tuple[list[Statement], int]] = {}
                        parse_ok = True
                        for cl in if_stmt.clauses:
                            cc = cl.condition
                            while isinstance(cc, ParenExpr):
                                cc = cc.expr
                            if not (isinstance(cc, BinaryExpr) and cc.op == "=="):
                                parse_ok = False
                                break
                            state_k: int | None = None
                            if isinstance(cc.left, IdentifierExpr) and cc.left.name == sw_name and isinstance(cc.right, NumberLiteral) and type(cc.right.value) is int:
                                state_k = cc.right.value
                            elif isinstance(cc.right, IdentifierExpr) and cc.right.name == sw_name and isinstance(cc.left, NumberLiteral) and type(cc.left.value) is int:
                                state_k = cc.left.value
                            if state_k is None or not cl.body.statements:
                                parse_ok = False
                                break
                            last_st = cl.body.statements[-1]
                            if not (
                                isinstance(last_st, AssignStmt)
                                and len(last_st.targets) == 1
                                and isinstance(last_st.targets[0], IdentifierExpr)
                                and last_st.targets[0].name == cur_v
                                and len(last_st.values) == 1
                            ):
                                parse_ok = False
                                break
                            upd = _extract_cff_mod_offset(last_st.values[0], cur_v)
                            if upd is None or upd[2] != mod_val:
                                parse_ok = False
                                break
                            payload: list[Statement] = []
                            for pst in cl.body.statements[:-1]:
                                if isinstance(pst, DoStmt):
                                    payload.extend(pst.body.statements)
                                else:
                                    payload.append(pst)
                            cases[state_k] = (payload, upd[1])

                        if parse_ok and cases:
                            cur_state = m_init[1] % mod_val
                            end_state = m_end[1] % mod_val
                            linear: list[Statement] = []
                            visited_states: set[int] = set()
                            steps_limit = len(cases) + 2
                            while cur_state != end_state and steps_limit > 0:
                                steps_limit -= 1
                                if cur_state in visited_states or cur_state not in cases:
                                    parse_ok = False
                                    break
                                visited_states.add(cur_state)
                                payload, delta = cases[cur_state]
                                linear.extend(payload)
                                cur_state = (cur_state + delta) % mod_val
                            if parse_ok and cur_state == end_state:
                                out.extend(linear)
                                i += 4
                                continue
        out.append(stmts[i])
        i += 1
    return out


def _unflatten_polynomial_cff(stmts: list[Statement]) -> list[Statement]:
    """Trace modular dispatchers without executing their semantic payloads.

    The base is deliberately unknown: only the relative state is relevant.
    Reject dispatchers whose payload references control locals or whose trace
    depends on the base, rather than guessing an order from source positions.
    """
    out: list[Statement] = []
    i = 0
    while i < len(stmts):
        matched = False
        for width in (4, 5):
            group = stmts[i:i + width]
            if len(group) != width or not isinstance(group[-1], (WhileStmt, RepeatStmt)):
                continue
            init = group[:-1]
            if not all(isinstance(s, LocalStmt) and len(s.names) == len(s.values) == 1 for s in init):
                continue
            base, cur, end = (s.names[0].name for s in init[:3])
            start = _extract_cff_mod_offset(init[1].values[0], base)
            finish = _extract_cff_mod_offset(init[2].values[0], base)
            if start is None or finish is None or start[2] != finish[2]:
                continue
            loop = group[-1]
            body = loop.body.statements
            if not body or not isinstance(body[-1], IfStmt):
                continue
            controls = {s.names[0].name for s in init}
            locals_ = body[:-1]
            if not all(isinstance(s, LocalStmt) and len(s.names) == len(s.values) == 1 for s in locals_):
                continue
            controls.update(s.names[0].name for s in locals_)

            def trace(base_value: int) -> list[Statement] | None:
                env: dict[str, Any] = {base: base_value}
                for s in init[1:]:
                    ok, value = _eval_opaque_const(s.values[0], env)
                    if not ok:
                        return None
                    env[s.names[0].name] = value
                result: list[Statement] = []
                seen: set[Any] = set()
                for _ in range(len(body[-1].clauses) + 1):
                    ok, cond = _eval_opaque_const(loop.condition, env)
                    if not ok:
                        return None
                    if cond == isinstance(loop, RepeatStmt):
                        return result
                    if env[cur] in seen:
                        return None
                    seen.add(env[cur])
                    for s in locals_:
                        ok, value = _eval_opaque_const(s.values[0], env)
                        if not ok:
                            return None
                        env[s.names[0].name] = value
                    selected = None
                    for clause in body[-1].clauses:
                        ok, value = _eval_opaque_const(clause.condition, env)
                        if not ok:
                            return None
                        if value:
                            selected = clause.body.statements
                            break
                    if selected is None:
                        return None
                    updated = False
                    for s in selected:
                        if (isinstance(s, AssignStmt) and len(s.targets) == len(s.values) == 1
                                and isinstance(s.targets[0], IdentifierExpr) and s.targets[0].name in controls):
                            ok, value = _eval_opaque_const(s.values[0], env)
                            if not ok:
                                return None
                            env[s.targets[0].name] = value
                            updated |= s.targets[0].name == cur
                        else:
                            payload = s.body.statements if isinstance(s, DoStmt) else [s]
                            if _references_any(payload, controls):
                                return None
                            result.extend(payload)
                    if not updated:
                        return None
                return None

            linear = trace(0)
            other = trace(start[2] - 1)
            if linear is not None and other is not None and linear == other:
                out.extend(linear)
                i += width
                matched = True
                break
        if not matched:
            out.append(stmts[i])
            i += 1
    return out


# ---------------------------------------------------------------------------
# AST Dead-Code / Anti-Tamper Slicer for Nerix Handler Functions
# ---------------------------------------------------------------------------


def _eval_opaque_const(expr: Expr, const_env: dict[str, Any]) -> tuple[bool, Any]:
    """Evaluate simple constant arithmetic / comparisons inside opaque Nerix guards."""
    if isinstance(expr, ParenExpr):
        return _eval_opaque_const(expr.expr, const_env)
    if isinstance(expr, NilLiteral):
        return True, None
    if isinstance(expr, BooleanLiteral):
        return True, expr.value
    if isinstance(expr, NumberLiteral):
        return True, expr.value
    if isinstance(expr, StringLiteral):
        txt = expr.as_utf8_text()
        return (txt is not None), txt
    if isinstance(expr, IdentifierExpr):
        if expr.name in const_env:
            return True, const_env[expr.name]
        return False, None
    if isinstance(expr, UnaryExpr):
        ok, v = _eval_opaque_const(expr.operand, const_env)
        if not ok:
            return False, None
        if expr.op == "not":
            return True, not (v is not None and v is not False)
        if expr.op == "-" and isinstance(v, (int, float)):
            return True, -v
        if expr.op == "#" and isinstance(v, str):
            return True, len(v)
        return False, None
    if isinstance(expr, BinaryExpr):
        ok1, lv = _eval_opaque_const(expr.left, const_env)
        if expr.op == "and" and ok1 and not (lv is not None and lv is not False):
            return True, lv
        if expr.op == "or" and ok1 and (lv is not None and lv is not False):
            return True, lv
        ok2, rv = _eval_opaque_const(expr.right, const_env)
        if not (ok1 and ok2):
            return False, None
        op = expr.op
        if op == "==":
            return True, (type(lv) is type(rv) and lv == rv) if (not isinstance(lv, (int, float)) or not isinstance(rv, (int, float))) else (lv == rv)
        if op == "~=":
            ok_eq, eqv = _eval_opaque_const(BinaryExpr("==", expr.left, expr.right), const_env)
            return ok_eq, not eqv
        if isinstance(lv, (int, float)) and isinstance(rv, (int, float)):
            if op == "<":
                return True, lv < rv
            if op == "<=":
                return True, lv <= rv
            if op == ">":
                return True, lv > rv
            if op == ">=":
                return True, lv >= rv
            if op == "+":
                return True, lv + rv
            if op == "-":
                return True, lv - rv
            if op == "*":
                return True, lv * rv
            if op == "/" and rv != 0:
                return True, lv / rv
            if op == "//" and rv != 0:
                return True, lv // rv
            if op == "%" and rv != 0:
                return True, lv % rv
        return False, None
    return False, None


def _is_dead_decoy_stmt(stmt: Statement, state_param: str, known_upvals: set[str]) -> bool:
    """Identify local-only obfuscator decoy computations / checksum loops inside handlers."""
    if isinstance(stmt, EmptyStmt):
        return True
    if isinstance(stmt, CallStmt):
        c = stmt.call
        if isinstance(c, CallExpr) and isinstance(c.callee, MemberExpr):
            if c.callee.member == "clock":
                return True
        if isinstance(c, CallExpr) and isinstance(c.callee, IdentifierExpr):
            # Keep explicit error call only inside active semantic blocks if not dead
            return False
    return False


def _references_any(node: Any, names: set[str]) -> bool:
    if isinstance(node, IdentifierExpr):
        return node.name in names
    if isinstance(node, MemberExpr):
        return _references_any(node.base, names)
    if isinstance(node, list):
        return any(_references_any(x, names) for x in node)
    if hasattr(node, "__dataclass_fields__"):
        for fname in node.__dataclass_fields__:
            if fname == "span":
                continue
            val = getattr(node, fname)
            if val is not None and _references_any(val, names):
                return True
    return False


def _slice_stmts(
    stmts: list[Statement],
    state_param: str,
    known_upvals: set[str],
    const_env: dict[str, Any],
    *,
    preserve_decrypt_tail: bool = False,
    parent_aliases: set[str] | None = None,
    extra_roots: tuple[str, ...] = (),
) -> list[Statement]:
    """Prune opaque always-false watchdog branches and unrelated local decoy loops."""
    important_roots = {state_param} | set(extra_roots) | known_upvals
    alias_roots: set[str] = set(important_roots) | set(parent_aliases or ())
    kept: list[Statement] = []

    def _track_alias(name: str, val: Any) -> None:
        if name not in alias_roots and isinstance(val, (IdentifierExpr, MemberExpr, IndexExpr)):
            if _references_any(val, alias_roots):
                alias_roots.add(name)

    for st in stmts:
        if isinstance(st, LocalStmt):
            if len(st.names) == 1 and len(st.values) == 1:
                ok, cval = _eval_opaque_const(st.values[0], const_env)
                if ok:
                    const_env[st.names[0].name] = cval
                _track_alias(st.names[0].name, st.values[0])
            kept.append(st)
            continue

        if isinstance(st, AssignStmt):
            if (
                len(st.targets) == 1
                and len(st.values) == 1
                and isinstance(st.targets[0], MemberExpr)
                and isinstance(st.targets[0].base, IdentifierExpr)
                and st.targets[0].base.name == state_param
                and isinstance(st.values[0], BinaryExpr)
                and st.values[0].op in ("+", "-")
                and isinstance(st.values[0].left, MemberExpr)
                and isinstance(st.values[0].left.base, IdentifierExpr)
                and st.values[0].left.base.name == state_param
                and st.values[0].left.member == st.targets[0].member
                and isinstance(st.values[0].right, NumberLiteral)
                and st.values[0].right.value == 0
            ):
                continue
            # Drop write-only decoy step counters like `O4 = O4 - -1`, `i6_ = 0 - (-i6_ - 1)`, or `Q[24] = -(-Q[24] - 1)`
            if (
                len(st.targets) == 1
                and len(st.values) == 1
                and isinstance(st.values[0], (BinaryExpr, UnaryExpr))
            ):
                tgt = st.targets[0]
                t_root = tgt
                while isinstance(t_root, IndexExpr):
                    t_root = t_root.base
                is_upval_target = isinstance(t_root, IdentifierExpr) and t_root.name in known_upvals
                if is_upval_target and (
                    isinstance(tgt, IdentifierExpr)
                    or (isinstance(tgt, IndexExpr) and isinstance(tgt.index, NumberLiteral))
                ):
                    tgt_fmt = _fmt_node(tgt)
                    def _only_self_or_num(e: Any) -> bool:
                        if isinstance(e, ParenExpr):
                            return _only_self_or_num(e.expr)
                        if isinstance(e, NumberLiteral):
                            return True
                        if isinstance(e, (IdentifierExpr, IndexExpr)):
                            return _fmt_node(e) == tgt_fmt
                        if isinstance(e, UnaryExpr) and e.op == "-":
                            return _only_self_or_num(e.operand)
                        if isinstance(e, BinaryExpr):
                            return _only_self_or_num(e.left) and _only_self_or_num(e.right)
                        return False
                    if _only_self_or_num(st.values[0]):
                        continue
            # Propagate constant updates if any
            if len(st.targets) == 1 and isinstance(st.targets[0], IdentifierExpr) and len(st.values) == 1:
                tname = st.targets[0].name
                ok, cval = _eval_opaque_const(st.values[0], const_env)
                if ok:
                    const_env[tname] = cval
                else:
                    const_env.pop(tname, None)
                _track_alias(tname, st.values[0])
            kept.append(st)
            continue

        if isinstance(st, IfStmt):
            # Evaluate opaque constant clauses and check tamper/watchdog flags (`l5 == 495587` etc.)
            if not _references_any(st, alias_roots):
                # Pure opaque local decoy block
                continue

            # Fold statically known clauses
            new_clauses = []
            resolved_else = False
            for cl in st.clauses:
                ok, cval = _eval_opaque_const(cl.condition, const_env)
                if ok:
                    if cval is not None and cval is not False:
                        inner = _slice_stmts(cl.body.statements, state_param, known_upvals, dict(const_env), preserve_decrypt_tail=preserve_decrypt_tail, parent_aliases=alias_roots, extra_roots=extra_roots)
                        kept.extend(inner)
                        resolved_else = True
                        break
                    continue
                sub_body = _slice_stmts(cl.body.statements, state_param, known_upvals, dict(const_env), preserve_decrypt_tail=preserve_decrypt_tail, parent_aliases=alias_roots, extra_roots=extra_roots)
                if sub_body:
                    new_clauses.append((cl.condition, sub_body))

            if resolved_else:
                continue

            sub_else: list[Statement] | None = None
            if st.else_body is not None:
                eb = _slice_stmts(st.else_body.statements, state_param, known_upvals, dict(const_env), preserve_decrypt_tail=preserve_decrypt_tail, parent_aliases=alias_roots, extra_roots=extra_roots)
                if eb:
                    sub_else = eb

            if not new_clauses and sub_else is not None:
                kept.extend(sub_else)
                continue
            if not new_clauses and sub_else is None:
                continue

            from core.ast.nodes import IfClause
            kept.append(
                IfStmt(
                    clauses=[IfClause(condition=c, body=Block(statements=b)) for c, b in new_clauses],
                    else_body=(Block(statements=sub_else) if sub_else is not None else None),
                )
            )
            continue

        if isinstance(st, DoStmt):
            if not _references_any(st, alias_roots):
                continue
            # Drop DoStmt if it only declares/updates local vars inside the do..end block
            # (e.g. decoy `_fv` integrity accumulators or `RETCNT` modular decoy blocks).
            do_locals: set[str] = set()
            has_escape = False
            def _check_do(node: Any) -> None:
                nonlocal has_escape
                if isinstance(node, LocalStmt):
                    for ln in node.names:
                        do_locals.add(ln.name)
                elif isinstance(node, ReturnStmt):
                    has_escape = True
                elif isinstance(node, AssignStmt):
                    for t in node.targets:
                        if isinstance(t, IdentifierExpr):
                            if t.name not in do_locals:
                                has_escape = True
                        else:
                            has_escape = True
                elif isinstance(node, CallStmt):
                    has_escape = True
                elif isinstance(node, list):
                    for x in node:
                        _check_do(x)
                elif hasattr(node, "__dataclass_fields__"):
                    for fn in node.__dataclass_fields__:
                        if fn != "span":
                            _check_do(getattr(node, fn))
            _check_do(st.body.statements)
            if not has_escape:
                continue
            kept.append(st)
            continue

        if isinstance(st, (NumericForStmt, GenericForStmt, WhileStmt, RepeatStmt)):
            if not _references_any(st, alias_roots):
                continue
            kept.append(st)
            continue

        kept.append(st)

    # Dead local decoy pruning inside the handler slice:
    # Keep ONLY statements referencing `important_roots` OR transitively needed by them!
    def _lhs_names(stmt: Statement) -> set[str]:
        if isinstance(stmt, LocalStmt):
            return {ln.name for ln in stmt.names}
        if isinstance(stmt, AssignStmt):
            out: set[str] = set()
            for t in stmt.targets:
                if isinstance(t, IdentifierExpr):
                    out.add(t.name)
                elif isinstance(t, (IndexExpr, MemberExpr)):
                    b = t.base
                    while isinstance(b, (IndexExpr, MemberExpr)):
                        b = b.base
                    if isinstance(b, IdentifierExpr):
                        out.add(b.name)
            return out
        return set()

    def _rhs_names(stmt: Statement) -> set[str]:
        reads: set[str] = set()
        def walk_reads(n: Any) -> None:
            if isinstance(n, IdentifierExpr):
                reads.add(n.name)
            elif isinstance(n, list):
                for x in n:
                    walk_reads(x)
            elif hasattr(n, "__dataclass_fields__"):
                for fn in n.__dataclass_fields__:
                    if fn == "span":
                        continue
                    walk_reads(getattr(n, fn))
        if isinstance(stmt, LocalStmt):
            for v in stmt.values:
                walk_reads(v)
        elif isinstance(stmt, AssignStmt):
            for v in stmt.values:
                walk_reads(v)
            for t in stmt.targets:
                if isinstance(t, IndexExpr):
                    walk_reads(t.base)
                    walk_reads(t.index)
                elif isinstance(t, MemberExpr):
                    walk_reads(t.base)
        else:
            walk_reads(stmt)
        return reads

    # Track local table/state aliases (e.g. `local z2fa = i72.Il`) so writes like
    # `z2fa[z2fd - 1] = ...` are recognized as mutations of VM state/tables.
    alias_roots: set[str] = set(important_roots)
    changed_alias = True
    while changed_alias:
        changed_alias = False
        for st in kept:
            if isinstance(st, LocalStmt) and len(st.names) == 1 and len(st.values) == 1:
                lname = st.names[0].name
                if lname not in alias_roots and isinstance(st.values[0], (IdentifierExpr, MemberExpr, IndexExpr)):
                    if _references_any(st.values[0], alias_roots):
                        alias_roots.add(lname)
                        changed_alias = True
            elif isinstance(st, AssignStmt) and len(st.targets) == 1 and isinstance(st.targets[0], IdentifierExpr) and len(st.values) == 1:
                tname = st.targets[0].name
                if tname not in alias_roots and isinstance(st.values[0], (IdentifierExpr, MemberExpr, IndexExpr)):
                    if _references_any(st.values[0], alias_roots):
                        alias_roots.add(tname)
                        changed_alias = True

    live: set[str] = set(important_roots)
    must_keep = [False] * len(kept)
    for idx, st in enumerate(kept):
        # Always keep control/call statements, mutations of important_roots or their table aliases, or known_upvals refs
        lhs = _lhs_names(st)
        has_table_write = isinstance(st, AssignStmt) and any(
            isinstance(t, (IndexExpr, MemberExpr)) for t in st.targets
        )
        if not isinstance(st, (LocalStmt, AssignStmt)):
            must_keep[idx] = True
            live.update(_rhs_names(st))
        elif lhs & important_roots or (has_table_write and (lhs & alias_roots)) or _references_any(st, known_upvals):
            must_keep[idx] = True
            live.update(_rhs_names(st))

    changed = True
    while changed:
        changed = False
        for idx in range(len(kept) - 1, -1, -1):
            st = kept[idx]
            if must_keep[idx]:
                before = len(live)
                live.update(_rhs_names(st))
                if len(live) != before:
                    changed = True
                continue
            lhs = _lhs_names(st)
            if lhs & live:
                must_keep[idx] = True
                live.update(_rhs_names(st))
                changed = True

    return [st for idx, st in enumerate(kept) if must_keep[idx]]


def slice_handler_body(
    func_body: FunctionBody,
    *,
    known_upvals: set[str] | None = None,
) -> tuple[Block, str]:
    """Return dead-code-pruned Block and state parameter name for a VM handler."""
    params = [p.name for p in func_body.params]
    state_param = params[0] if params else "ST"
    extra_roots = tuple(params[1:]) if len(params) == 3 else ()
    upvals = set(known_upvals or ())
    const_env: dict[str, Any] = {}
    folded_stmts = fold_const_arith(func_body.body.statements)
    unflattened_stmts = _unflatten_cff_stmts(folded_stmts)
    sliced = _slice_stmts(
        unflattened_stmts,
        state_param,
        upvals,
        const_env,
        extra_roots=extra_roots,
    )
    return Block(statements=sliced), state_param


# ---------------------------------------------------------------------------
# Canonicalization & Read-Only Alias Expansion
# ---------------------------------------------------------------------------


def _expand_canonical_aliases(
    lines: list[str],
    outer_aliases: dict[str, str] | None = None,
) -> tuple[str, dict[str, str]]:
    """Run 3-pass read-only local alias expansion on already-canonicalized lines."""
    hoisted_locals: set[str] = set()
    for ln in lines:
        m_hoist = re.match(r"^\s*local\s+([A-Za-z_]\w*(?:\s*,\s*[A-Za-z_]\w*)*)\s*$", ln)
        if m_hoist:
            for item in m_hoist.group(1).split(","):
                hoisted_locals.add(item.strip())

    if outer_aliases:
        local_assigned: set[str] = set(hoisted_locals)
        for ln in lines:
            m_as = re.match(r"^\s*(?:local\s+)?([A-Za-z_]\w*)\s*=", ln)
            if m_as:
                local_assigned.add(m_as.group(1))
            m_for = re.match(r"^\s*for\s+([A-Za-z_]\w*(?:\s*,\s*[A-Za-z_]\w*)*)\b", ln)
            if m_for:
                for item in m_for.group(1).split(","):
                    local_assigned.add(item.strip())
        active_outer = {k: v for k, v in outer_aliases.items() if k not in local_assigned}
        if active_outer:
            patched_lines: list[str] = []
            for ln in lines:
                cur = ln
                for vname, rhs in active_outer.items():
                    cur = re.sub(rf"\b{re.escape(vname)}\b", lambda _m, r=rhs: r, cur)
                patched_lines.append(cur)
            lines = patched_lines

    collected_handle_aliases: dict[str, str] = {}
    _HANDLE_TARGETS = ("STK", "LOC", "UPV", "INSN", "PROTO", "GLOBALS", "MRET", "JMPTBL", "PROTOS")

    for _pass in range(3):
        assign_counts: dict[str, int] = {}
        for ln in lines:
            m_as = re.match(r"^\s*(?:local\s+)?([A-Za-z_]\w*)\s*=", ln)
            if m_as:
                v = m_as.group(1)
                assign_counts[v] = assign_counts.get(v, 0) + 1

        aliases: dict[str, str] = {}
        kept_lines: list[str] = []
        alias_rhs_re = re.compile(
            r"^(?:"
            r"STK|SP|LOC|UPV|INSN|PC|PROTO|MRET|NMRET|JMPTBL|GLOBALS|PROTOS"
            r"|INSN\[\d+\](?:\s*[+\-]\s*\d+)?"
            r"|(?:STK|LOC|UPV|PROTO)\[INSN\[\d+\](?:\s*[+\-]\s*\d+)?\]"
            r"|JMPTBL\[[^\]]+\]"
            r")$"
        )
        for decl_idx, ln in enumerate(lines):
            m_decl = re.match(r"^(\s*)local\s+([A-Za-z_]\w*)\s*=\s*(.+?)\s*$", ln)
            m_hoist_assign = (
                None
                if m_decl
                else re.match(r"^(\s*)([A-Za-z_]\w*)\s*=\s*(.+?)\s*$", ln)
            )
            matched = m_decl or m_hoist_assign
            if matched:
                vname, rhs = matched.group(2), matched.group(3)
                is_valid_decl = bool(m_decl) or (
                    vname in hoisted_locals
                    and not any(
                        re.search(rf"\b{re.escape(vname)}\b", lines[k])
                        for k in range(decl_idx)
                        if not re.match(r"^\s*local\s+[A-Za-z_]\w*(?:\s*,\s*[A-Za-z_]\w*)*\s*$", lines[k])
                    )
                    and not any(re.search(rf"\bfor\s+{re.escape(vname)}\b", lines[k]) for k in range(len(lines)))
                )
                if is_valid_decl and assign_counts.get(vname, 0) == 1 and alias_rhs_re.match(rhs):
                    vname_re = re.escape(vname)
                    rhs_re = re.escape(rhs)
                    use_indices = [
                        k for k in range(decl_idx + 1, len(lines))
                        if re.search(rf"\b{vname_re}\b", lines[k])
                    ]
                    last_use = max(use_indices) if use_indices else decl_idx
                    vname_mutated = any(
                        re.search(rf"^\s*{vname_re}(?:\[[^\]]*\])*\s*=", lines[k])
                        for k in range(len(lines))
                        if k != decl_idx
                    )
                    rhs_clobbered_before_use = any(
                        re.search(rf"^\s*{rhs_re}\s*=", lines[k])
                        for k in range(decl_idx + 1, last_use)
                    )
                    is_mutated_target = vname_mutated or rhs_clobbered_before_use
                    if not is_mutated_target or rhs in _HANDLE_TARGETS:
                        aliases[vname] = rhs
                        if rhs in _HANDLE_TARGETS:
                            collected_handle_aliases[vname] = rhs
                        continue
            kept_lines.append(ln)

        if not aliases:
            break
        new_lines: list[str] = []
        for ln in kept_lines:
            cur = ln
            for vname, rhs in aliases.items():
                cur = re.sub(rf"\b{re.escape(vname)}\b", lambda _m, r=rhs: r, cur)
            new_lines.append(cur)
        lines = new_lines

    return "\n".join(lines).strip(), collected_handle_aliases


def _normalize_src(
    block: Block,
    state_param: str,
    schema: VMFieldSchema,
    outer_aliases: dict[str, str] | None = None,
    *,
    slot_perm: tuple[int, ...] | None = None,
    ki_param: str | None = None,
    insn_param: str | None = None,
    factory_upv: str | None = None,
) -> str:
    """Canonicalize VM fields, expand read-only local aliases, and fold string_map calls."""
    return _normalize_with_aliases(
        block,
        state_param,
        schema,
        outer_aliases=outer_aliases,
        slot_perm=slot_perm,
        ki_param=ki_param,
        insn_param=insn_param,
        factory_upv=factory_upv,
    )[0]


def _normalize_with_aliases(
    block: Block,
    state_param: str,
    schema: VMFieldSchema,
    outer_aliases: dict[str, str] | None = None,
    *,
    slot_perm: tuple[int, ...] | None = None,
    ki_param: str | None = None,
    insn_param: str | None = None,
    factory_upv: str | None = None,
) -> tuple[str, dict[str, str]]:
    """Canonicalize VM fields and return `(canonical_src, table_handle_aliases)`."""
    raw = _fmt_node(block)
    st = re.escape(state_param)

    if factory_upv and schema.boot_upv and factory_upv != schema.boot_upv:
        raw = re.sub(rf"\b{re.escape(factory_upv)}(?=\[)", schema.boot_upv, raw)

    # Fold constant string decryptor calls (e.g. `I2[8](121, 3321149666)` -> `'next'`)
    if schema.string_map:
        for args_key, txt in schema.string_map.items():
            if len(args_key) == 2:
                pat_s = rf"\b[A-Za-z_]\w*(?:\[\d+\])?\(\s*{args_key[0]}\s*,\s*{args_key[1]}\s*\)"
                raw = re.sub(pat_s, repr(txt), raw)

    # Order matters: longer/specific field mappings before generic `state_param` substitution
    replacements: list[tuple[str, str]] = []
    if schema.stack:
        replacements.append((rf"\b{st}\.{re.escape(schema.stack)}\b", "STK"))
    if schema.sp:
        replacements.append((rf"\b{st}\.{re.escape(schema.sp)}\b", "SP"))
    if schema.locals:
        replacements.append((rf"\b{st}\.{re.escape(schema.locals)}\b", "LOC"))
    if schema.upvals:
        replacements.append((rf"\b{st}\.{re.escape(schema.upvals)}\b", "UPV"))
    if schema.insn:
        replacements.append((rf"\b{st}\.{re.escape(schema.insn)}\b", "INSN"))
    if schema.pc:
        replacements.append((rf"\b{st}\.{re.escape(schema.pc)}\b", "PC"))
    if schema.proto:
        replacements.append((rf"\b{st}\.{re.escape(schema.proto)}\b", "PROTO"))
    if schema.pi:
        replacements.append((rf"\b{st}\.{re.escape(schema.pi)}\b", "PI"))
    if schema.q_field:
        replacements.append((rf"\b{st}\.{re.escape(schema.q_field)}\b", "Q"))
    if schema.ki_field:
        replacements.append((rf"\b{st}\.{re.escape(schema.ki_field)}\b", "KI"))
    if schema.vararg_tbl:
        replacements.append((rf"\b{st}\.{re.escape(schema.vararg_tbl)}\b", "VARARGS"))
    if schema.vararg_cnt:
        replacements.append((rf"\b{st}\.{re.escape(schema.vararg_cnt)}\b", "VARARG_CNT"))
    if schema.mret:
        replacements.append((rf"\b{st}\.{re.escape(schema.mret)}\b", "MRET"))
    if schema.mret_count:
        replacements.append((rf"\b{st}\.{re.escape(schema.mret_count)}\b", "NMRET"))
    if schema.ret_var:
        replacements.append((rf"\b{st}\.{re.escape(schema.ret_var)}\b", "RETVAL"))
    if schema.ret_count_var:
        replacements.append((rf"\b{st}\.{re.escape(schema.ret_count_var)}\b", "RETCNT"))
    if schema.jmp_tbl:
        replacements.append((re.escape(schema.jmp_tbl) + r"(?!\w)(?=\[)", "JMPTBL"))
    if schema.prng_fn:
        replacements.append((re.escape(schema.prng_fn) + r"(?=\()", "PRNG"))
    if schema.token_fn:
        replacements.append((re.escape(schema.token_fn) + rf"\(\s*{st}\s*,\s*([^)]+)\)", r"\1"))
    if schema.kdec_fn:
        replacements.append((re.escape(schema.kdec_fn) + r"(?=\()", "KDEC"))
    if schema.globals_var:
        replacements.append((re.escape(schema.globals_var) + r"(?!\w)(?=\[)", "GLOBALS"))
    if schema.protos_tbl:
        replacements.append((re.escape(schema.protos_tbl) + r"(?!\w)(?=\[)", "PROTOS"))
    if schema.closure_fn:
        replacements.append((re.escape(schema.closure_fn) + r"(?=\()", "MAKE_CLOSURE"))

    for pat, rep in replacements:
        raw = re.sub(pat, rep, raw)

    # Collapse V1.0.9 3-arg `KDEC(kidx, ST, kidx)` -> `KDEC(kidx, ST)` and strip dead `#kpool` tamper check
    raw = re.sub(rf"\bKDEC\(\s*([^,]+?)\s*,\s*{st}\s*,\s*\1\s*\)", f"KDEC(\\1, {state_param})", raw)
    raw = re.sub(
        r"(?m)^[ \t]*if\b[^\n]*\bthen\s*\n[ \t]*\w+\s*=\s*1\s*\+\s*\w+\s*%\s*#[^\n]+\n[ \t]*end\s*\n?",
        "",
        raw,
    )

    # Replace any remaining `<state_param>.` with `ST.` so field aliases expand uniformly
    # Use negative lookbehind `(?<!\.)` so fields sharing the same name as `state_param`
    # (e.g. `ST._0` when `state_param == "_0"`) are never corrupted into `ST.ST`.
    raw = re.sub(rf"(?<!\.)\b{st}\.", "ST.", raw)
    raw = re.sub(rf"(?<!\.)\b{st}\b", "ST", raw)

    if ki_param and ki_param != state_param:
        raw = re.sub(rf"(?<!\.)\b{re.escape(ki_param)}\b", "KI", raw)

    if insn_param and slot_perm:
        # Handlers may hoist declarations (`local t, k; t = insn_param`).
        # Resolve all single-assigned descriptor aliases before permuting slots;
        # otherwise SELF/GETTABLE can be mistaken for a plain constant load.
        ip_re = re.escape(insn_param)
        descriptor_aliases = {insn_param}
        assignments = re.findall(
            r"(?m)^[ \t]*(?:local\s+)?([A-Za-z_]\w*)\s*=\s*([^\n]+)$", raw
        )
        counts = {}
        for name, _ in assignments:
            counts[name] = counts.get(name, 0) + 1
        while True:
            found = {name for name, rhs in assignments
                     if counts[name] == 1 and rhs.strip() in descriptor_aliases}
            if found <= descriptor_aliases:
                break
            descriptor_aliases.update(found)
        for alias in descriptor_aliases - {insn_param}:
            alias_re = re.escape(alias)
            raw = re.sub(
                rf"(?m)^[ \t]*(?:local\s+)?{alias_re}\s*=\s*(?:{'|'.join(map(re.escape, descriptor_aliases))})\s*\n?",
                "", raw,
            )
            raw = re.sub(rf"(?<!\.)\b{alias_re}(?=\[)", "INSN", raw)
        raw = re.sub(rf"(?<!\.)\b{ip_re}(?=\[)", "INSN", raw)
        perm_map = {idx: i_slot for i_slot, idx in enumerate(slot_perm, 1)}
        raw = re.sub(
            r"\bINSN\[(\d+)\]",
            lambda m: f"INSN[{perm_map[int(m.group(1))]}]" if int(m.group(1)) in perm_map else m.group(0),
            raw,
        )

    return _expand_canonical_aliases(raw.splitlines(), outer_aliases=outer_aliases)


# ---------------------------------------------------------------------------
# Superoperator Segmentation & Canonical Classification
# ---------------------------------------------------------------------------


def _split_superop_segments(
    stmts: list[Statement],
    state_param: str,
    schema: VMFieldSchema,
) -> list[list[Statement]]:
    """Split concatenated superoperator handler AST statements into sequential sub-op blocks."""
    if len(stmts) < 3:
        return [stmts]

    st_pat = re.escape(state_param)
    sp_pat = re.escape(schema.sp) if schema.sp else r"\w+"
    stk_pat = re.escape(schema.stack) if schema.stack else r"\w+"

    stk_aliases: set[str] = {f"{state_param}.{schema.stack}"} if schema.stack else set()
    sp_aliases: set[str] = {f"{state_param}.{schema.sp}"} if schema.sp else set()

    def _stk_expr_pat() -> str:
        opts = sorted({re.escape(x) for x in stk_aliases} | {rf"{st_pat}\.{stk_pat}"}, key=len, reverse=True)
        return "(?:" + "|".join(opts) + ")"

    def _sp_expr_pat() -> str:
        opts = sorted({re.escape(x) for x in sp_aliases} | {rf"{st_pat}\.{sp_pat}"}, key=len, reverse=True)
        return "(?:" + "|".join(opts) + ")"

    groups: list[list[Statement]] = []
    cur: list[Statement] = []
    declared_in_cur: set[str] = set()

    def _stmt_updates_sp(st: Statement) -> bool:
        s = _fmt_node(st)
        return bool(re.search(rf"^\s*{st_pat}\.{sp_pat}\s*=\s*(?:{st_pat}\.{sp_pat}|\w+)\s*[+\-]", s))

    def _stmt_pushes_const(st: Statement) -> bool:
        s = _fmt_node(st)
        return bool(re.search(rf"^\s*{_stk_expr_pat()}\[{_sp_expr_pat()}\]\s*=\s*(?:nil|true|false)\s*$", s))

    def _stmt_pushes_top(st: Statement) -> bool:
        s = _fmt_node(st).strip()
        sp_p = _sp_expr_pat()
        stk_p = _stk_expr_pat()
        m = re.match(rf"^{stk_p}\[{sp_p}\]\s*=\s*(.+)$", s)
        if not m:
            return False
        rhs = m.group(1).strip()
        if re.match(r"^(?:not\s+|#|-|[A-Za-z_]\w*(?:\[[A-Za-z0-9_]+\]|\.[A-Za-z_]\w*)*\.bnot\()", rhs):
            return False
        if re.search(rf"{stk_p}\[{sp_p}\]", rhs):
            return False
        return True

    def _update_aliases(st: Statement) -> None:
        s = _fmt_node(st).strip()
        m_stk = re.match(rf"^(?:local\s+)?([A-Za-z_]\w*)\s*=\s*{st_pat}\.{stk_pat}\s*$", s)
        if m_stk:
            stk_aliases.add(m_stk.group(1))
        m_sp = re.match(rf"^(?:local\s+)?([A-Za-z_]\w*)\s*=\s*{st_pat}\.{sp_pat}\s*$", s)
        if m_sp:
            sp_aliases.add(m_sp.group(1))

    def _stmt_starts_new_op(
        st: Statement,
        prev_had_sp: bool,
        prev_pushed_const: bool,
        prev_pushed_top: bool,
    ) -> bool:
        if isinstance(st, LocalStmt):
            lnames = {ln.name for ln in st.names}
            if lnames & declared_in_cur:
                return True
        s = _fmt_node(st)
        stk_p = _stk_expr_pat()
        sp_p = _sp_expr_pat()
        if prev_pushed_const and (
            isinstance(st, NumericForStmt)
            or re.match(rf"^\s*local\s+\w+\s*=\s*{st_pat}\.{stk_pat}\s*$", s)
        ):
            return True
        if prev_pushed_top:
            if re.match(rf"^\s*local\s+\w+\s*=\s*{st_pat}\.{stk_pat}\s*$", s):
                return True
            if re.match(rf"^\s*local\s+\w+\s*=\s*{stk_p}\[{sp_p}\]\s*$", s):
                return True
            if re.match(
                rf"^\s*{stk_p}\[{sp_p}\]\s*=\s*(?:not\s+|#|-|[A-Za-z_]\w*(?:\[[A-Za-z0-9_]+\]|\.[A-Za-z_]\w*)*\.bnot\()",
                s,
            ):
                return True
        if not prev_had_sp:
            return False
        if re.match(rf"^\s*{st_pat}\.{sp_pat}\s*=\s*(?:{st_pat}\.{sp_pat}|[A-Za-z_]\w*)\s*\+\s*1\s*$", s):
            return True
        if re.match(rf"^\s*{stk_p}\[{sp_p}\s*-\s*1\]\s*=\s*{stk_p}\[{sp_p}\]\s*$", s):
            return True
        if re.match(rf"^\s*local\s+\w+\s*=\s*{st_pat}\.{sp_pat}\s*$", s):
            return True
        return False

    saw_sp_update = False
    saw_const_push = False
    saw_top_push = False
    for st in stmts:
        if cur and _stmt_starts_new_op(st, saw_sp_update, saw_const_push, saw_top_push):
            groups.append(cur)
            cur = [st]
            declared_in_cur = {ln.name for ln in st.names} if isinstance(st, LocalStmt) else set()
            _update_aliases(st)
            saw_sp_update = _stmt_updates_sp(st)
            saw_const_push = _stmt_pushes_const(st)
            saw_top_push = _stmt_pushes_top(st)
        else:
            cur.append(st)
            if isinstance(st, LocalStmt):
                declared_in_cur.update(ln.name for ln in st.names)
            _update_aliases(st)
            if _stmt_updates_sp(st):
                saw_sp_update = True
            if _stmt_pushes_const(st):
                saw_const_push = True
            if _stmt_pushes_top(st):
                saw_top_push = True
    if cur:
        groups.append(cur)
    return groups


def _strip_brackets(text: str) -> str:
    """Replace `[...]` index substrings with `[]` so index arithmetic (`[SP - 1]`) is ignored."""
    out: list[str] = []
    depth = 0
    for ch in text:
        if ch == "[":
            if depth == 0:
                out.append("[]")
            depth += 1
        elif ch == "]":
            if depth > 0:
                depth -= 1
        elif depth == 0:
            out.append(ch)
    return "".join(out)


_NON_COMMUTATIVE_BINOPS = frozenset({"-", "/", "//", "%", "^", "..", "<", "<=", ">", ">="})


def _detect_stk_binop_swapped(lines_up_to: list[str], rhs: str, op_token: str) -> bool:
    """Return True when a non-commutative stack binary op evaluates `STK[SP] <op> STK[SP - 1]` instead of `STK[SP - 1] <op> STK[SP]`."""
    if op_token not in _NON_COMMUTATIVE_BINOPS:
        return False
    stk_names = {"STK"}
    sp_names = {"SP"}
    stk_vars: dict[str, int] = {}
    sp_decremented = False
    for prev in lines_up_to:
        ps = prev.strip()
        sp_alt_cur = "|".join(re.escape(x) for x in sp_names)
        if re.match(rf"^(?:{sp_alt_cur})\s*=\s*(?:{sp_alt_cur})\s*-\s*1\b", ps):
            sp_decremented = True
            continue
        m_v = re.match(r"^(?:local\s+)?([A-Za-z_]\w*)\s*=\s*(.+)$", ps)
        if m_v:
            vn, vr = m_v.group(1), m_v.group(2).strip()
            stk_alt_cur = "|".join(re.escape(x) for x in stk_names)
            if vr in stk_names:
                stk_names.add(vn)
            elif vr in sp_names:
                sp_names.add(vn)
            elif re.match(rf"^(?:{stk_alt_cur})\[(?:{sp_alt_cur})\]$", vr):
                stk_vars[vn] = -1 if sp_decremented else 0
            elif re.match(rf"^(?:{stk_alt_cur})\[(?:{sp_alt_cur})\s*-\s*1\]$", vr):
                stk_vars[vn] = -2 if sp_decremented else -1

    stk_alt = "|".join(re.escape(x) for x in stk_names)
    sp_alt = "|".join(re.escape(x) for x in sp_names)

    def _slot_of(expr_s: str) -> int | None:
        es = expr_s.strip()
        if re.match(rf"^(?:{stk_alt})\[(?:{sp_alt})\]$", es):
            return -1 if sp_decremented else 0
        if re.match(rf"^(?:{stk_alt})\[(?:{sp_alt})\s*-\s*1\]$", es):
            return -2 if sp_decremented else -1
        return stk_vars.get(es)

    if f" {op_token} " in _strip_brackets(rhs):
        parts = rhs.split(f" {op_token} ", 1)
        if len(parts) == 2:
            ls, rs = _slot_of(parts[0]), _slot_of(parts[1])
            if ls == 0 and rs == -1:
                return True
    m_call = re.search(rf"\.{re.escape(op_token)}\(\s*([^,]+?)\s*,\s*([^)]+?)\s*\)", rhs)
    if m_call:
        ls, rs = _slot_of(m_call.group(1)), _slot_of(m_call.group(2))
        if ls == 0 and rs == -1:
            return True
    return False


def _classify_canonical_chunk(hid: int, canon: str) -> HandlerSpec | None:
    """Classify a single canonicalized handler action sequence."""
    s = canon.strip()
    if not s or (
        "JMPTBL[" not in s
        and "STK" not in s
        and "LOC" not in s
        and "RETVAL" not in s
        and "MRET" not in s
        and "PROTO[" not in s
        and "SP" not in s
    ):
        return HandlerSpec(hid=hid, kind="NOP", mode="SHARED", canonical_src=s)

    has_sp = ("SP" in s)
    has_pc_jmp = ("JMPTBL[" in s)

    # DECRYPT_TAIL (mutates PROTO[...])
    if "PROTO[" in s and ("bxor" in s or "PROTO[5]" in s or "PROTO[6]" in s or "PROTO[8]" in s):
        return HandlerSpec(
            hid=hid,
            kind="DECRYPT_TAIL",
            mode="STK" if has_sp else "REG",
            canonical_src=s,
        )

    # Structured loop helpers (shared across STK and REG)
    has_loc = "LOC[" in s or bool(re.search(r"^\s*local\s+\w+\s*=\s*LOC\s*$", s, re.M))
    if has_loc:
        if has_pc_jmp and ("NMRET" in s or "MRET" in s) and s.count("JMPTBL[") == 1:
            return HandlerSpec(
                hid=hid,
                kind="TFORLOOP",
                mode="SHARED",
                jump_slot=3,
                canonical_src=s,
            )
        if s.count("JMPTBL[") >= 2 and "INSN[3]" in s and "INSN[4]" in s:
            return HandlerSpec(
                hid=hid,
                kind="FORSTEP",
                mode="SHARED",
                jump_slot=3,
                alt_jump_slot=4,
                canonical_src=s,
            )
        if has_pc_jmp and "MRET =" not in s and "NMRET" not in s and ("INSN[3]" in s or " + 1]" in s) and ("< " in s or "> " in s or "<=" in s or ">=" in s) and not has_sp:
            return HandlerSpec(
                hid=hid,
                kind="FORCHECK",
                mode="SHARED",
                jump_slot=3,
                canonical_src=s,
            )
        if "+ 3]" in s and "+ 2]" in s and "+ 1]" in s and not has_pc_jmp:
            return HandlerSpec(
                hid=hid,
                kind="FORPREP_STK_BOX" if has_sp else "FORPREP_REG_BOX",
                mode="SHARED",
                canonical_src=s,
            )
        if "+ 2]" in s and "+ 1]" in s and not has_pc_jmp and "RETVAL" not in s:
            return HandlerSpec(
                hid=hid,
                kind="TFORPREP_STK" if has_sp else "TFORPREP_REG",
                mode="SHARED",
                canonical_src=s,
            )

    # Pure jump instructions (`return JMPTBL[...]` or `PC = JMPTBL[...]`)
    if has_pc_jmp:
        mj_slot = re.search(r"\[(\d+)\]\s*-\s*PRNG\(", s)
        slot = int(mj_slot.group(1)) if mj_slot else (3 if "INSN[3]" in s else 2)
        if "STK" in s:
            if "if not " in s or "== nil" in s or "nil ==" in s or "== false" in s or "false ==" in s:
                return HandlerSpec(
                    hid=hid,
                    kind="STK_JMPF" if has_sp else "REG_JMPF",
                    mode="STK" if has_sp else "REG",
                    jump_slot=slot,
                    canonical_src=s,
                )
            if "if " in s:
                return HandlerSpec(
                    hid=hid,
                    kind="STK_JMPT" if has_sp else "REG_JMPT",
                    mode="STK" if has_sp else "REG",
                    jump_slot=slot,
                    canonical_src=s,
                )
        return HandlerSpec(
            hid=hid,
            kind="STK_JMP",
            mode="SHARED",
            jump_slot=slot,
            canonical_src=s,
        )

    # Calls & Tailcalls
    if "MRET = r" in s or ("(function(...)" in s and "NMRET =" in s):
        is_tail = "RETVAL =" in s
        is_var = bool(re.search(r"for\s+\w+\s*=\s*1,\s*NMRET\b|for\s+.+?do[\s\S]*?\bMRET\[", s))
        if is_tail:
            if has_sp:
                kind = "STK_TAILCALL_VAR" if is_var else "STK_TAILCALL"
                return HandlerSpec(hid=hid, kind=kind, mode="STK", canonical_src=s)
            kind = "REG_TAILCALL_VAR" if is_var else "REG_TAILCALL"
            return HandlerSpec(hid=hid, kind=kind, mode="REG", canonical_src=s)
        if has_sp:
            kind = "STK_CALL_VAR" if is_var else "STK_CALL"
            return HandlerSpec(hid=hid, kind=kind, mode="STK", canonical_src=s)
        kind = "REG_CALL_VAR" if is_var else "REG_CALL"
        return HandlerSpec(hid=hid, kind=kind, mode="REG", canonical_src=s)

    # Return instructions (write RETVAL and RETCNT)
    if "RETVAL =" in s:
        if has_sp:
            if "for " not in s and "RETCNT = NMRET" in s:
                return HandlerSpec(hid=hid, kind="RETURN_ZERO_MVAR", mode="SHARED", canonical_src=s)
            if "NMRET" in s or "MRET[" in s:
                return HandlerSpec(hid=hid, kind="STK_RETURN_VAR", mode="STK", canonical_src=s)
            return HandlerSpec(hid=hid, kind="STK_RETURN", mode="STK", canonical_src=s)
        if "INSN[2]" not in s and "NMRET" in s:
            return HandlerSpec(hid=hid, kind="RETURN_ZERO_MVAR", mode="SHARED", canonical_src=s)
        if "NMRET" in s or "MRET[" in s:
            return HandlerSpec(hid=hid, kind="REG_RETURN_VAR", mode="REG", canonical_src=s)
        return HandlerSpec(hid=hid, kind="REG_RETURN", mode="REG", canonical_src=s)

    if "RETCNT = NMRET" in s and "SP" not in s and "STK" not in s:
        return HandlerSpec(hid=hid, kind="RETURN_ZERO_MVAR", mode="SHARED", canonical_src=s)

    # SETLIST / SETLIST_VAR (exclude closure builders that fill an upvalue array `{}` and call `MAKE_CLOSURE`,
    # and exclude STK_POPN loops that clear `STK[SP - p + 1] = nil` without indexing a destination table)
    if "MAKE_CLOSURE(" not in s and not re.search(r"local\s+\w+\s*=\s*\{\}\s*\n\s*(?:for|while)\s+", s):
        if ("for " in s or "while " in s) and ("NMRET" in s and "[#" in s):
            kind = "STK_SETLIST_VAR" if has_sp else "REG_SETLIST_VAR"
            return HandlerSpec(hid=hid, kind=kind, mode="STK" if has_sp else "REG", canonical_src=s)
        if (
            ("for " in s or "while " in s)
            and "MRET" not in s
            and "INSN[" in s
            and not re.search(r"STK\[SP\s*-\s*\w+[^\]]*\]\s*=\s*nil", s)
            and re.search(
                r"^\s*(?:(?!STK\b)\w+|STK\[(?:[^\[\]]|\[[^\[\]]*\])+\])\[(?:[^\[\]]|\[[^\[\]]*\])+\]\s*=",
                s,
                re.MULTILINE,
            )
        ):
            kind = "STK_SETLIST" if has_sp else "REG_SETLIST"
            return HandlerSpec(hid=hid, kind=kind, mode="STK" if has_sp else "REG", canonical_src=s)

    # Closures
    if "MAKE_CLOSURE(" in s or "PROTOS[" in s or ("function(" in s and "..." in s):
        if has_sp:
            return HandlerSpec(hid=hid, kind="STK_CLOSURE", mode="STK", canonical_src=s)
        return HandlerSpec(hid=hid, kind="REG_CLOSURE", mode="REG", canonical_src=s)

    # SELF_K
    if "KDEC" in s and ("SP + 1" in s and "+ 1" in s or ("INSN[4]" in s and "INSN[3]" in s)):
        if not has_sp and "INSN[4]" in s:
            return HandlerSpec(hid=hid, kind="REG_SELF_K", mode="REG", k_slot=2, canonical_src=s)
        if has_sp and "+ 1]" in s and "SP = " in s and "GLOBALS" not in s:
            lines = [ln.strip() for ln in s.splitlines() if ln.strip()]
            if sum(1 for ln in lines if "= " in ln and "]" in ln.split("=", 1)[0] and "nil" not in ln) >= 2:
                return HandlerSpec(hid=hid, kind="STK_SELF_K", mode="STK", k_slot=2, canonical_src=s)

    # VARARG (`MRET = varargs, NMRET = nvarargs`, zero `INSN[` refs)
    if ("MRET =" in s and "NMRET =" in s and "INSN[" not in s) or (
        "VARARGS[" in s and "MRET =" in s and "NMRET =" in s
    ):
        return HandlerSpec(hid=hid, kind="STK_VARARG", mode="SHARED", canonical_src=s)

    # EXPAND_MVAR / PACK_MVAR / GETMRET
    if "MRET[" in s or "MRET" in s:
        if "NMRET =" in s and "INSN[2]" in s and "INSN[3]" in s:
            return HandlerSpec(
                hid=hid,
                kind="STK_PACK_MVAR" if has_sp else "REG_PACK_MVAR",
                mode="STK" if has_sp else "REG",
                canonical_src=s,
            )
        if "INSN[3]" in s and "INSN[4]" in s and not has_sp:
            return HandlerSpec(hid=hid, kind="REG_EXPAND_MVAR", mode="REG", canonical_src=s)
        if "INSN[2]" in s and "INSN[3]" in s and has_sp and "NMRET" in s:
            return HandlerSpec(hid=hid, kind="STK_EXPAND_MVAR", mode="STK", canonical_src=s)
        if not has_sp:
            if "INSN[3]" in s:
                return HandlerSpec(hid=hid, kind="REG_GETMRET", mode="REG", canonical_src=s)
            return HandlerSpec(hid=hid, kind="REG_GETMRET1", mode="REG", canonical_src=s)
        if "INSN[2]" in s:
            return HandlerSpec(hid=hid, kind="STK_GETMRET", mode="STK", canonical_src=s)
        return HandlerSpec(hid=hid, kind="STK_GETMRET1", mode="STK", canonical_src=s)

    # Constant / Global ops (`KDEC`)
    if "KDEC" in s:
        m_ks = re.search(r"\bINSN\[(\d+)\]\s*-\s*", s)
        k_sl = int(m_ks.group(1)) if m_ks else 2
        if "GLOBALS" in s:
            if has_sp:
                if re.search(r"\bSP\s*=\s*\w+\s*\+\s*1\b", s):
                    return HandlerSpec(hid=hid, kind="STK_GETGLOBAL", mode="STK", k_slot=k_sl, canonical_src=s)
                return HandlerSpec(hid=hid, kind="STK_SETGLOBAL", mode="STK", k_slot=k_sl, canonical_src=s)
            m_sg = re.search(r"GLOBALS\[[^\n]+\]\s*=\s*STK\[INSN\[(\d+)\]\]", s)
            if m_sg:
                return HandlerSpec(
                    hid=hid,
                    kind="REG_SETGLOBAL",
                    mode="REG",
                    k_slot=k_sl,
                    src_slot=int(m_sg.group(1)),
                    canonical_src=s,
                )
            if re.search(r"GLOBALS\[(?:[^\[\]]|\[[^\[\]]*\])+\]\s*=", s):
                return HandlerSpec(hid=hid, kind="REG_SETGLOBAL", mode="REG", k_slot=k_sl, canonical_src=s)
            m_gd = re.search(r"STK\[INSN\[(\d+)\]\]\s*=", s)
            return HandlerSpec(
                hid=hid,
                kind="REG_GETGLOBAL",
                mode="REG",
                k_slot=k_sl,
                dst_slot=int(m_gd.group(1)) if m_gd else 3,
                canonical_src=s,
            )
        if has_sp:
            return HandlerSpec(hid=hid, kind="STK_LOADK", mode="STK", k_slot=k_sl, canonical_src=s)
        m_ld = re.search(r"STK\[INSN\[(\d+)\]\]\s*=", s)
        return HandlerSpec(
            hid=hid,
            kind="REG_LOADK",
            mode="REG",
            k_slot=k_sl,
            dst_slot=int(m_ld.group(1)) if m_ld else 3,
            canonical_src=s,
        )

    # Upvalue ops (`UPV`)
    if "UPV[" in s:
        m_uv = re.search(r"UPV\[INSN\[(\d+)\]\]", s)
        uv_sl = int(m_uv.group(1)) if m_uv else 2
        m_st = re.search(r"STK\[INSN\[(\d+)\]\]", s)
        st_sl = int(m_st.group(1)) if m_st else 3
        if "[1]" in s:
            if has_sp:
                if re.search(r"UPV\[(?:[^\[\]]|\[[^\[\]]*\])+\]\[1\]\s*=", s):
                    return HandlerSpec(hid=hid, kind="STK_SETUPVAL_BOX", mode="STK", canonical_src=s)
                return HandlerSpec(hid=hid, kind="STK_GETUPVAL_BOX", mode="STK", canonical_src=s)
            if re.search(r"UPV\[(?:[^\[\]]|\[[^\[\]]*\])+\]\[1\]\s*=", s):
                return HandlerSpec(hid=hid, kind="REG_SETUPVAL_BOX", mode="REG", dst_slot=uv_sl, src_slot=st_sl, canonical_src=s)
            return HandlerSpec(hid=hid, kind="REG_GETUPVAL_BOX", mode="REG", src_slot=uv_sl, dst_slot=st_sl, canonical_src=s)
        if has_sp:
            return HandlerSpec(hid=hid, kind="STK_GETUPVAL_RAW", mode="STK", canonical_src=s)
        return HandlerSpec(hid=hid, kind="REG_GETUPVAL_RAW", mode="REG", src_slot=uv_sl, dst_slot=st_sl, canonical_src=s)

    # Local ops (`LOC`)
    if "LOC[" in s:
        _br = r"(?:[^\[\]]|\[[^\[\]]*\])+"
        m_lv = re.search(r"LOC\[INSN\[(\d+)\]\]", s)
        lv_sl = int(m_lv.group(1)) if m_lv else 2
        m_sv = re.search(r"STK\[INSN\[(\d+)\]\]", s)
        sv_sl = int(m_sv.group(1)) if m_sv else 3
        if re.search(rf"LOC\[{_br}\]\s*=\s*\{{\}}", s):
            return HandlerSpec(hid=hid, kind="STK_NEW_EMPTY_LOCAL", mode="SHARED", dst_slot=lv_sl, canonical_src=s)
        if re.search(rf"LOC\[{_br}\]\s*=\s*\{{LOC\[", s):
            return HandlerSpec(hid=hid, kind="STK_BOX_LOCAL", mode="SHARED", dst_slot=lv_sl, canonical_src=s)
        if has_sp:
            if re.search(rf"LOC\[{_br}\]\s*=\s*\{{", s):
                return HandlerSpec(hid=hid, kind="STK_SETLOCAL_BOX", mode="STK", canonical_src=s)
            if re.search(rf"LOC\[{_br}\]\[1\]\s*=", s):
                return HandlerSpec(hid=hid, kind="STK_SETLOCAL_UNBOX", mode="STK", canonical_src=s)
            if "[1]" in s:
                return HandlerSpec(hid=hid, kind="STK_GETLOCAL_BOX", mode="STK", canonical_src=s)
            if re.search(rf"LOC\[{_br}\]\s*=", s):
                return HandlerSpec(hid=hid, kind="STK_SETLOCAL", mode="STK", canonical_src=s)
            return HandlerSpec(hid=hid, kind="STK_GETLOCAL", mode="STK", canonical_src=s)
        if re.search(rf"LOC\[{_br}\]\s*=\s*\{{", s):
            return HandlerSpec(hid=hid, kind="REG_SETLOCAL_BOX", mode="REG", dst_slot=lv_sl, src_slot=sv_sl, canonical_src=s)
        if re.search(rf"LOC\[{_br}\]\[1\]\s*=", s):
            return HandlerSpec(hid=hid, kind="REG_SETLOCAL_UNBOX", mode="REG", dst_slot=lv_sl, src_slot=sv_sl, canonical_src=s)
        if "[1]" in s:
            return HandlerSpec(hid=hid, kind="REG_GETLOCAL_BOX", mode="REG", src_slot=lv_sl, dst_slot=sv_sl, canonical_src=s)
        if re.search(rf"LOC\[{_br}\]\s*=", s):
            return HandlerSpec(hid=hid, kind="REG_SETLOCAL", mode="REG", dst_slot=lv_sl, src_slot=sv_sl, canonical_src=s)
        return HandlerSpec(hid=hid, kind="REG_GETLOCAL", mode="REG", src_slot=lv_sl, dst_slot=sv_sl, canonical_src=s)

    if "= {}" in s:
        if has_sp:
            return HandlerSpec(hid=hid, kind="STK_NEWTABLE", mode="STK", canonical_src=s)
        m_nt = re.search(r"STK\[INSN\[(\d+)\]\]\s*=\s*\{\}", s)
        return HandlerSpec(hid=hid, kind="REG_NEWTABLE", mode="REG", dst_slot=int(m_nt.group(1)) if m_nt else 2, canonical_src=s)

    _br2 = r"(?:[^\[\]]|\[(?:[^\[\]]|\[[^\[\]]*\])*\])+"

    # REG GETTABLE / SETTABLE
    if not has_sp:
        m_rset = re.search(rf"STK\[INSN\[(\d+)\]\]\[STK\[INSN\[(\d+)\]\]\]\s*=\s*(.+)", s)
        if m_rset or re.search(rf"(?:STK|{_br2})\[{_br2}\]\[{_br2}\]\s*=", s):
            if m_rset:
                v_slots = re.findall(r"INSN\[(\d+)\]", m_rset.group(3))
                return HandlerSpec(
                    hid=hid,
                    kind="REG_SETTABLE",
                    mode="REG",
                    dst_slot=int(m_rset.group(1)),
                    left_slot=int(m_rset.group(2)),
                    right_slot=int(v_slots[0]) if v_slots else 4,
                    canonical_src=s,
                )
            return HandlerSpec(hid=hid, kind="REG_SETTABLE", mode="REG", canonical_src=s)
        m_rget = re.search(rf"STK\[INSN\[(\d+)\]\]\s*=\s*([^\n]+)", s)
        if re.search(rf"=\s*(?:STK|{_br2})\[{_br2}\]\[{_br2}\]", s):
            if m_rget:
                rhs_slots = re.findall(r"INSN\[(\d+)\]", m_rget.group(2))
                if len(rhs_slots) >= 2:
                    return HandlerSpec(
                        hid=hid,
                        kind="REG_GETTABLE",
                        mode="REG",
                        dst_slot=int(m_rget.group(1)),
                        left_slot=int(rhs_slots[0]),
                        right_slot=int(rhs_slots[1]),
                        canonical_src=s,
                    )
            return HandlerSpec(hid=hid, kind="REG_GETTABLE", mode="REG", canonical_src=s)

    # bit32 binary/unary ops
    s_lines = s.splitlines()
    for bf in _BIT32_BINARY_OPS:
        if f".{bf}(" in s:
            if has_sp:
                b_idx = next((idx for idx, ln in enumerate(s_lines) if f".{bf}(" in ln), len(s_lines))
                swapped = _detect_stk_binop_swapped(s_lines[:b_idx], s_lines[b_idx] if b_idx < len(s_lines) else "", bf)
                return HandlerSpec(hid=hid, kind="STK_BINOP", mode="STK", op=bf, swap_operands=swapped, canonical_src=s)
            m_dst = re.search(r"STK\[INSN\[(\d+)\]\]\s*=", s)
            dst_sl = int(m_dst.group(1)) if m_dst else 2
            m_call = re.search(rf"\.{bf}\((.+)\)", s)
            ls, rs = 3, 4
            if m_call:
                call_slots = [int(x) for x in re.findall(r"INSN\[(\d+)\]", m_call.group(1))]
                if len(call_slots) >= 2:
                    ls, rs = call_slots[0], call_slots[1]
            return HandlerSpec(
                hid=hid,
                kind="REG_BINOP",
                mode="REG",
                op=bf,
                dst_slot=dst_sl,
                left_slot=ls,
                right_slot=rs,
                canonical_src=s,
            )
    if ".bnot(" in s:
        m_dst = re.search(r"STK\[INSN\[(\d+)\]\]\s*=", s)
        m_src = re.search(r"\.bnot\([^\n]*?INSN\[(\d+)\]", s)
        return HandlerSpec(
            hid=hid,
            kind="STK_UNOP" if has_sp else "REG_UNOP",
            mode="STK" if has_sp else "REG",
            op="bnot",
            dst_slot=(int(m_dst.group(1)) if m_dst else 2) if not has_sp else None,
            src_slot=(int(m_src.group(1)) if m_src else 3) if not has_sp else None,
            canonical_src=s,
        )

    # Unary ops (#, -, not)
    for line in s.splitlines():
        if "=" in line:
            lhs, rhs = line.split("=", 1)
            lhs_s = lhs.strip()
            if not (lhs_s.startswith("STK") or lhs_s.startswith("local ")):
                continue
            rhs_clean = _strip_brackets(rhs).strip()
            unop: str | None = None
            if rhs_clean.startswith("#"):
                unop = "#"
            elif rhs_clean.startswith("not "):
                unop = "not"
            elif rhs_clean.startswith("-") and not rhs_clean[1:2].isdigit():
                unop = "-"
            if unop is not None:
                if has_sp:
                    return HandlerSpec(hid=hid, kind="STK_UNOP", mode="STK", op=unop, canonical_src=s)
                m_dst = re.search(r"STK\[INSN\[(\d+)\]\]\s*=", s)
                rhs_slots = [int(x) for x in re.findall(r"INSN\[(\d+)\]", rhs)]
                all_slots = [int(x) for x in re.findall(r"INSN\[(\d+)\]", s)]
                dst_sl = int(m_dst.group(1)) if m_dst else (all_slots[0] if all_slots else 2)
                src_sl = rhs_slots[0] if rhs_slots else (all_slots[1] if len(all_slots) >= 2 else dst_sl)
                return HandlerSpec(
                    hid=hid,
                    kind="REG_UNOP",
                    mode="REG",
                    op=unop,
                    dst_slot=dst_sl,
                    src_slot=src_sl,
                    canonical_src=s,
                )

    # Standard binary ops (strip `[...]` before matching so `[SP - 1]` never mimics `-`,
    # and restrict to lines assigning to `STK[...]` or local temps — never `SP = SP - 1` or decoys).
    for op in _STD_BINOPS:
        for line_idx, line in enumerate(s_lines):
            if "=" in line:
                lhs, rhs = line.split("=", 1)
                lhs_s = lhs.strip()
                if not (lhs_s.startswith("STK[") or lhs_s.startswith("local ")):
                    continue
                rhs_nobrk = _strip_brackets(rhs)
                if f" {op} " in rhs_nobrk:
                    if has_sp:
                        swapped = _detect_stk_binop_swapped(s_lines[:line_idx], rhs, op)
                        return HandlerSpec(
                            hid=hid,
                            kind="STK_BINOP",
                            mode="STK",
                            op=op,
                            swap_operands=swapped,
                            canonical_src=s,
                        )
                    m_dst = re.search(r"STK\[INSN\[(\d+)\]\]", lhs)
                    dst_sl = int(m_dst.group(1)) if m_dst else 2
                    rhs_slots = [int(x) for x in re.findall(r"INSN\[(\d+)\]", rhs)]
                    if len(rhs_slots) >= 2:
                        ls, rs = rhs_slots[0], rhs_slots[1]
                    else:
                        ls, rs = 3, 4
                    return HandlerSpec(
                        hid=hid,
                        kind="REG_BINOP",
                        mode="REG",
                        op=op,
                        dst_slot=dst_sl,
                        left_slot=ls,
                        right_slot=rs,
                        canonical_src=s,
                    )

    # STK GETTABLE / SETTABLE (H18..H21)
    if has_sp:
        m_st = re.search(r"^\s*(?!STK\b)(\w+)\[(\w+)\]\s*=\s*(\w+)\s*$", s, re.MULTILINE)
        if m_st and ("SP = SP - 3" in s or "SP = SP - 2" in s):
            if "SP = SP - 2" in s:
                return HandlerSpec(hid=hid, kind="STK_SETTABLE_KEEP", mode="STK", canonical_src=s)
            t_var, k_var, v_var = m_st.group(1), m_st.group(2), m_st.group(3)
            var_src: dict[str, str] = {}
            for ln in s.splitlines():
                m_loc = re.match(r"\s*local\s+(\w+)\s*=\s*(STK\[[^\]]+\])\s*$", ln)
                if m_loc:
                    var_src[m_loc.group(1)] = m_loc.group(2)
            if var_src.get(t_var) == "STK[SP - 1]" and var_src.get(k_var) == "STK[SP]" and var_src.get(v_var) == "STK[SP - 2]":
                return HandlerSpec(hid=hid, kind="STK_SETTABLE_POP_VK", mode="STK", canonical_src=s)
            return HandlerSpec(hid=hid, kind="STK_SETTABLE_POP", mode="STK", canonical_src=s)
        if "STK[SP - 1] = " in s and re.search(r"STK\[SP - 1\]\s*=\s*(?!STK\b)\w+\[\w+\]", s):
            return HandlerSpec(hid=hid, kind="STK_GETTABLE", mode="STK", canonical_src=s)

    # Literals (nil, true, false)
    if "= nil" in s:
        if has_sp:
            if "for " in s and "SP = " in s:
                return HandlerSpec(hid=hid, kind="STK_POPN", mode="STK", canonical_src=s)
            if "STK[SP - 1] = STK[SP]" in s or re.search(r"\w+\[\w+\s*-\s*1\]\s*=", s):
                return HandlerSpec(hid=hid, kind="STK_NIP", mode="STK", canonical_src=s)
            return HandlerSpec(hid=hid, kind="STK_LOADNIL", mode="STK", canonical_src=s)
        m_nil = re.search(r"STK\[INSN\[(\d+)\]\]\s*=\s*nil", s)
        return HandlerSpec(hid=hid, kind="REG_LOADNIL", mode="REG", dst_slot=int(m_nil.group(1)) if m_nil else 2, canonical_src=s)
    if "= true" in s:
        if has_sp:
            return HandlerSpec(hid=hid, kind="STK_LOADBOOL", mode="STK", bool_val=True, canonical_src=s)
        m_bt = re.search(r"STK\[INSN\[(\d+)\]\]\s*=\s*true", s)
        return HandlerSpec(hid=hid, kind="REG_LOADBOOL", mode="REG", bool_val=True, dst_slot=int(m_bt.group(1)) if m_bt else 2, canonical_src=s)
    if "= false" in s:
        if has_sp:
            return HandlerSpec(hid=hid, kind="STK_LOADBOOL", mode="STK", bool_val=False, canonical_src=s)
        m_bf = re.search(r"STK\[INSN\[(\d+)\]\]\s*=\s*false", s)
        return HandlerSpec(hid=hid, kind="REG_LOADBOOL", mode="REG", bool_val=False, dst_slot=int(m_bf.group(1)) if m_bf else 2, canonical_src=s)

    # Stack / Register manipulation (DUP, NIP, SWAP, POPN, REG_MOVE, REG_SWAP)
    if has_sp:
        if "for " in s and "SP = " in s:
            return HandlerSpec(hid=hid, kind="STK_POPN", mode="STK", canonical_src=s)
        if re.search(rf"{_br2}\[SP\s*\+\s*1\]\s*=\s*{_br2}\[SP\]", s) and "SP = " in s:
            return HandlerSpec(hid=hid, kind="STK_DUP", mode="STK", canonical_src=s)
        if "STK[SP - 1] = " in s and "STK[SP] = " in s:
            return HandlerSpec(hid=hid, kind="STK_SWAP", mode="STK", canonical_src=s)
        if re.search(rf"{_br2}\[SP\s*-\s*1\]\s*=", s):
            return HandlerSpec(hid=hid, kind="STK_NIP", mode="STK", canonical_src=s)
    else:
        m_swp = re.search(
            r"local\s+(\w+)\s*=\s*STK\[INSN\[(\d+)\]\]\s*\n\s*STK\[INSN\[\2\]\]\s*=\s*STK\[INSN\[(\d+)\]\]\s*\n\s*STK\[INSN\[\3\]\]\s*=\s*\1\b",
            s,
        )
        if m_swp:
            return HandlerSpec(
                hid=hid,
                kind="REG_SWAP",
                mode="REG",
                left_slot=int(m_swp.group(2)),
                right_slot=int(m_swp.group(3)),
                canonical_src=s,
            )
        if "," in s and re.search(r"INSN\[(\d+)\].*INSN\[(\d+)\]", s):
            m_sw2 = re.search(r"STK\[INSN\[(\d+)\]\].*?STK\[INSN\[(\d+)\]\]\s*=", s)
            return HandlerSpec(
                hid=hid,
                kind="REG_SWAP",
                mode="REG",
                left_slot=int(m_sw2.group(1)) if m_sw2 else 2,
                right_slot=int(m_sw2.group(2)) if m_sw2 else 3,
                canonical_src=s,
            )
        m_mv = re.search(r"STK\[INSN\[(\d+)\]\]\s*=\s*STK\[INSN\[(\d+)\]\]", s)
        if m_mv:
            return HandlerSpec(
                hid=hid,
                kind="REG_MOVE",
                mode="REG",
                dst_slot=int(m_mv.group(1)),
                src_slot=int(m_mv.group(2)),
                canonical_src=s,
            )
        if "INSN[2]" in s and "INSN[3]" in s:
            return HandlerSpec(hid=hid, kind="REG_MOVE", mode="REG", canonical_src=s)

    return None


def _classify_bitpack_superop(hid: int, canon: str, outer_aliases: dict[str, str]) -> HandlerSpec | None:
    """Parse V1.0.9 bitpacked multi-reg superoperators into virtual slots + sub_ops."""
    lines = canon.splitlines()
    first_do_idx = next((i for i, ln in enumerate(lines) if ln.strip() == "do"), -1)
    if first_do_idx <= 0:
        return None

    header_lines = lines[:first_do_idx]
    word_specs: dict[str, tuple[int, int, int, int]] = {}
    f_specs: dict[str, BitpackField] = {}
    next_slot = 101

    xor_re = re.compile(
        r"^(?:local\s+)?([A-Za-z_]\w*)\s*=\s*[^\n]*?\.bxor\(\s*INSN\[(\d+)\]\s*,\s*\(\s*(.+?)\s*\)\s*%\s*(\d+)\s*\)\s*$"
    )
    floor_re = re.compile(
        r"^(?:local\s+)?([A-Za-z_]\w*)\s*=\s*[^\n]*?\.floor\(\s*([A-Za-z_]\w*)\s*/\s*(\d+)\s*\)\s*%\s*(\d+)\s*$"
    )
    band_rshift_re = re.compile(
        r"^(?:local\s+)?([A-Za-z_]\w*)\s*=\s*[^\n]*?\.band\(\s*[^\n]*?\.rshift\(\s*([A-Za-z_]\w*)\s*,\s*(\d+)\s*\)\s*,\s*(\d+)\s*\)\s*$"
    )
    extract_re = re.compile(
        r"^(?:local\s+)?([A-Za-z_]\w*)\s*=\s*[^\n]*?\.extract\(\s*([A-Za-z_]\w*)\s*,\s*(\d+)\s*,\s*(\d+)\s*\)\s*$"
    )

    for ln in header_lines:
        s = ln.strip()
        m_x = xor_re.match(s)
        if m_x:
            wvar, islot, key_expr, xmod = m_x.group(1), int(m_x.group(2)), m_x.group(3), int(m_x.group(4))
            m_k1 = re.match(r"^PI\s*\*\s*(\d+)\s*\+\s*(\d+)$", key_expr)
            m_k2 = re.match(r"^(\d+)\s*\+\s*PI\s*\*\s*(\d+)$", key_expr)
            if m_k1:
                mul, add = int(m_k1.group(1)), int(m_k1.group(2))
            elif m_k2:
                add, mul = int(m_k2.group(1)), int(m_k2.group(2))
            else:
                return None
            word_specs[wvar] = (islot, mul, add, xmod)
            continue

        m_f = floor_re.match(s)
        if m_f and m_f.group(2) in word_specs:
            fvar, wvar, div_v, mod_v = m_f.group(1), m_f.group(2), int(m_f.group(3)), int(m_f.group(4))
            islot, mul, add, xmod = word_specs[wvar]
            f_specs[fvar] = BitpackField(slot=next_slot, insn_slot=islot, mul=mul, add=add, xor_mod=xmod, divisor=div_v, mod=mod_v)
            next_slot += 1
            continue

        m_b = band_rshift_re.match(s)
        if m_b and m_b.group(2) in word_specs:
            fvar, wvar, sh, mask = m_b.group(1), m_b.group(2), int(m_b.group(3)), int(m_b.group(4))
            islot, mul, add, xmod = word_specs[wvar]
            f_specs[fvar] = BitpackField(slot=next_slot, insn_slot=islot, mul=mul, add=add, xor_mod=xmod, divisor=1 << sh, mod=mask + 1)
            next_slot += 1
            continue

        m_e = extract_re.match(s)
        if m_e and m_e.group(2) in word_specs:
            fvar, wvar, sh, wid = m_e.group(1), m_e.group(2), int(m_e.group(3)), int(m_e.group(4))
            islot, mul, add, xmod = word_specs[wvar]
            f_specs[fvar] = BitpackField(slot=next_slot, insn_slot=islot, mul=mul, add=add, xor_mod=xmod, divisor=1 << sh, mod=1 << wid)
            next_slot += 1
            continue

    if not f_specs:
        return None

    # Extract top-level `do ... end` blocks from lines[first_do_idx:]
    do_blocks: list[list[str]] = []
    cur_blk: list[str] | None = None
    depth = 0
    for ln in lines[first_do_idx:]:
        st = ln.strip()
        if cur_blk is None:
            if st == "do":
                cur_blk = []
                depth = 1
            continue
        if st == "do" or re.match(r"^(?:if\b.*\bthen|for\b.*\bdo|while\b.*\bdo|function\b)", st):
            depth += 1
        elif st == "end":
            depth -= 1
            if depth == 0:
                do_blocks.append(cur_blk)
                cur_blk = None
                continue
        elif st == "repeat":
            depth += 1
        elif st.startswith("until "):
            depth -= 1
        cur_blk.append(ln)

    if not do_blocks:
        return None

    sub_specs: list[HandlerSpec] = []
    for blk in do_blocks:
        patched: list[str] = []
        for ln in blk:
            cur = ln
            for fv, bf in f_specs.items():
                cur = re.sub(rf"\b{re.escape(fv)}\b", f"INSN[{bf.slot}]", cur)
            patched.append(cur)
        sub_canon, _ = _expand_canonical_aliases(patched, outer_aliases=outer_aliases)
        sp = _classify_canonical_chunk(hid, sub_canon)
        if sp is None:
            return None
        if sp.kind != "NOP":
            sub_specs.append(sp)

    if not sub_specs:
        return None

    kinds = [sp.kind for sp in sub_specs]
    return HandlerSpec(
        hid=hid,
        kind="SUPEROP:" + "+".join(kinds),
        mode="SUPEROP",
        sub_ops=tuple(sub_specs),
        bitpack_fields=tuple(f_specs.values()),
        canonical_src=canon,
    )


def classify_handler(
    hid: int,
    func_body: FunctionBody,
    schema: VMFieldSchema,
    *,
    known_upvals: set[str] | None = None,
    slot_perm: tuple[int, ...] | None = None,
    factory_upv: str | None = None,
) -> HandlerSpec:
    """Slice and classify a single Nerix VM opcode handler AST."""
    params = [p.name for p in func_body.params]
    ki_param = params[1] if len(params) == 3 else None
    insn_param = params[2] if len(params) == 3 else None

    sliced_block, state_param = slice_handler_body(func_body, known_upvals=known_upvals)
    canon, outer_aliases = _normalize_with_aliases(
        sliced_block,
        state_param,
        schema,
        slot_perm=slot_perm,
        ki_param=ki_param,
        insn_param=insn_param,
        factory_upv=factory_upv,
    )

    if slot_perm is not None or "8388608" in canon:
        bp_spec = _classify_bitpack_superop(hid, canon, outer_aliases)
        if bp_spec is not None:
            return bp_spec

    segments = _split_superop_segments(sliced_block.statements, state_param, schema)
    if len(segments) >= 2:
        sub_specs: list[HandlerSpec] = []
        ok = True
        for seg in segments:
            seg_canon = _normalize_src(
                Block(statements=seg),
                state_param,
                schema,
                outer_aliases=outer_aliases,
                slot_perm=slot_perm,
                ki_param=ki_param,
                insn_param=insn_param,
                factory_upv=factory_upv,
            )
            spec = _classify_canonical_chunk(hid, seg_canon)
            if spec is None:
                ok = False
                break
            sub_specs.append(spec)
        if ok and len(sub_specs) >= 2:
            sub_specs = [sp for sp in sub_specs if sp.kind != "NOP"]
            kinds = [sp.kind for sp in sub_specs]
            disallowed_super = {
                "FORPREP_STK_BOX", "FORPREP_REG_BOX", "FORCHECK", "FORSTEP",
                "TFORPREP_STK", "TFORPREP_REG", "TFORLOOP",
                "STK_CALL", "STK_CALL_VAR", "REG_CALL", "REG_CALL_VAR",
                "STK_TAILCALL", "STK_TAILCALL_VAR", "REG_TAILCALL", "REG_TAILCALL_VAR",
                "STK_RETURN", "STK_RETURN_VAR", "REG_RETURN", "REG_RETURN_VAR",
                "RETURN_ZERO_MVAR", "DECRYPT_TAIL",
                "STK_SETLIST", "STK_SETLIST_VAR", "REG_SETLIST", "REG_SETLIST_VAR",
                "STK_EXPAND_MVAR", "STK_PACK_MVAR", "REG_EXPAND_MVAR", "REG_PACK_MVAR",
            }
            setlist_newtable_super = (
                len(sub_specs) >= 2
                and kinds[0] == "STK_SETLIST"
                and all(k in ("STK_NEWTABLE", "STK_LOADNIL", "STK_LOADBOOL") for k in kinds[1:])
            )
            if len(sub_specs) >= 2 and (
                setlist_newtable_super or not any(k in disallowed_super for k in kinds)
            ):
                jmp_slot = next((sp.jump_slot for sp in sub_specs if sp.jump_slot is not None), None)
                alt_jmp_slot = next((sp.alt_jump_slot for sp in sub_specs if sp.alt_jump_slot is not None), None)
                k_slot = next((sp.k_slot for sp in sub_specs if sp.k_slot is not None), None)
                return HandlerSpec(
                    hid=hid,
                    kind="SUPEROP:" + "+".join(kinds),
                    mode="SUPEROP",
                    jump_slot=jmp_slot,
                    alt_jump_slot=alt_jmp_slot,
                    k_slot=k_slot,
                    sub_ops=tuple(sub_specs),
                    canonical_src=canon,
                )

    spec = _classify_canonical_chunk(hid, canon)
    if spec is not None:
        return spec
    return HandlerSpec(
        hid=hid,
        kind=f"UNKNOWN_H{hid}",
        mode="UNKNOWN",
        canonical_src=canon,
    )
