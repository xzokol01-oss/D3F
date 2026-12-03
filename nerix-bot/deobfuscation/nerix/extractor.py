"""Generic structural extractor for NerixLua V1 obfuscated modules.

Auto-discovers the VM state schema, bytecode tables, constant decoder, PRNG,
jump table, and instruction encoding parameters directly from the runtime scope
and parsed AST without relying on hardcoded obfuscator identifier names.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
import re
import struct
from typing import Any

from core.ast.nodes import Chunk, FunctionBody, NumberLiteral

from deobfuscation.nerix.minilua import LuaBuffer, LuaClosure, LuaTable, MiniLua, MiniLuaStop
from deobfuscation.nerix.opcodes import (
    HandlerSpec,
    VMFieldSchema,
    _fmt_node,
    classify_handler,
    fold_const_arith,
    slice_handler_body,
)


_WALK_FIELDS: dict[type, tuple[str, ...]] = {}


def _walk_ast(node: Any):
    stack = [node]
    push = stack.append
    pop = stack.pop
    fields_cache = _WALK_FIELDS
    while stack:
        cur = pop()
        yield cur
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


def _discover_proto_layout(chunk: Chunk) -> dict[str, int]:
    """Auto-discover proto descriptor indices `P[...]` and key block size from AST."""
    layout: dict[str, int] = {
        "nparams": 1,
        "pn": 2,
        "dmap": 7,
        "tail_end": 4,
        "ps": 5,
        "cs": 6,
        "dk": 8,
        "ds": 9,
        "p7": 10,
        "is_vararg": 11,
        "dk_block": 512,
    }

    for node in _walk_ast(chunk):
        if not isinstance(node, FunctionBody) or not (3 <= len(node.params) <= 6):
            continue
        # Quickly filter to the inner dispatch function (not the outer wrapper)
        if len(node.body.statements) > 80:
            continue
        folded_node = fold_const_arith(node)
        src = _fmt_node(folded_node)
        if "while " not in src or "bxor" not in src or "//" not in src:
            continue
        pi_param = folded_node.params[0].name
        m_p = re.search(rf"local\s+(\w+)\s*=\s*\w+(?:\[\d+\])*\[{re.escape(pi_param)}\]", src)
        if not m_p:
            continue
        pv = m_p.group(1)
        pv_re = re.escape(pv)

        m_while = re.search(
            r"while\s+(\w+)\s*<=\s*(\w+)\s+and\s+(\w+)\s*<\s*(\w+)\s+do", src
        )
        if not m_while:
            continue
        q_var, pn_var, ki_var, xa3_var = m_while.groups()

        m_cs_init = re.search(
            rf"local\s+(\w+)\s*=\s*{pv_re}\[(\d+)\]\s*\n\s*if\s+(?:\1\s*==\s*nil|nil\s*==\s*\1)\s+then",
            src,
        )
        if not m_cs_init:
            continue
        cs_var = m_cs_init.group(1)
        layout["cs"] = int(m_cs_init.group(2))

        m_dmap = re.search(
            rf"if\s+(?:{pv_re}\[(\d+)\]\s*==\s*nil|nil\s*==\s*{pv_re}\[(\d+)\])\s+then\s*\n\s*{pv_re}\[\d+\]\s*=",
            src,
        )
        if m_dmap:
            layout["dmap"] = int(m_dmap.group(1) or m_dmap.group(2))

        m_ps = re.search(rf"\b(\w+)\[{re.escape(ki_var)}\]\s*=\s*{re.escape(q_var)}\b", src)
        m_p7 = re.search(rf"\b(\w+)\[{re.escape(q_var)}\]\s*=\s*{re.escape(ki_var)}\b", src)
        m_dk = re.search(
            rf"\b(\w+)\[\({re.escape(ki_var)}\s*-\s*1\)\s*//\s*(\d+)\s*\+\s*1\]\s*=",
            src,
        )
        m_ds = re.search(rf"\b(\w+)\[{re.escape(q_var)}\]\s*=\s*\w+\.bxor\(", src)
        if not m_ds:
            # Luau buffer bytecode target: `writeu32(ds_var, (q_var - 1) * 4, bxor(...))`
            m_ds = re.search(
                rf"\b[A-Za-z_]\w*(?:\[\d+\])*\(\s*(\w+)\s*,\s*\(\s*{re.escape(q_var)}\s*-\s*1\s*\)\s*\*\s*4\s*,",
                src,
            )
        if m_dk:
            layout["dk_block"] = int(m_dk.group(2))

        var_roles: dict[str, str] = {cs_var: "cs"}
        if m_ps:
            var_roles[m_ps.group(1)] = "ps"
        if m_p7:
            var_roles[m_p7.group(1)] = "p7"
        if m_dk:
            var_roles[m_dk.group(1)] = "dk"
        if m_ds:
            var_roles[m_ds.group(1)] = "ds"

        for m_set in re.finditer(rf"^\s*{pv_re}\[(\d+)\]\s*=\s*(\w+)\s*$", src, re.MULTILINE):
            idx = int(m_set.group(1))
            rhs = m_set.group(2)
            if rhs in var_roles:
                layout[var_roles[rhs]] = idx
            elif rhs == "nil":
                layout["s0"] = idx

        m_pn = re.search(rf"local\s+{re.escape(pn_var)}\s*=\s*{pv_re}\[(\d+)\]", src)
        if m_pn:
            layout["pn"] = int(m_pn.group(1))
        m_xa3 = re.search(rf"local\s+{re.escape(xa3_var)}\s*=\s*{pv_re}\[(\d+)\]", src)
        if m_xa3:
            layout["tail_end"] = int(m_xa3.group(1))
        m_np = re.search(
            rf"local\s+(\w+)\s*=\s*{pv_re}\[(\d+)\]\s*\n\s*for\s+\w+\s*=\s*1,\s*\1(?:,\s*\d+)?\s+do",
            src,
        )
        if m_np:
            layout["nparams"] = int(m_np.group(2))
        m_va = re.search(
            rf"if\s+(?:{pv_re}\[(\d+)\]\s*==\s*1|1\s*==\s*{pv_re}\[(\d+)\])\s+then",
            src,
        )
        if m_va:
            layout["is_vararg"] = int(m_va.group(1) or m_va.group(2))
        break

    return layout


@dataclass
class DecodedInsn:
    """Single decoded instruction inside a Nerix VM prototype."""

    ki: int  # 1-based program counter
    hid: int  # 1-based handler id
    spec: HandlerSpec
    op: int  # raw opcode byte (0..255)
    a: int
    b: int
    c: int
    const_val: Any = None
    has_const: bool = False
    jump_target: int | None = None
    alt_jump_target: int | None = None
    extra_slots: dict[int, int] = field(default_factory=dict)

    def slot(self, idx: int) -> int:
        if idx == 1:
            return self.op
        if idx == 2:
            return self.a
        if idx == 3:
            return self.b
        if idx == 4:
            return self.c
        if idx == 5:
            return self.ki
        return self.extra_slots.get(idx, 0)


@dataclass
class DecodedProto:
    """Unpacked and decoded Nerix VM prototype."""

    pi: int  # 1-based prototype index
    nparams: int
    is_vararg: bool
    insns: list[DecodedInsn] = field(default_factory=list)


@dataclass
class ExtractedNerixVM:
    """Complete decoded Nerix VM payload recovered from a chunk."""

    protos: list[DecodedProto]
    handlers: dict[int, HandlerSpec]
    schema: VMFieldSchema
    inner_chunk: Chunk | None = None
    inner_source: str | None = None


def _is_int_array(tbl: LuaTable, min_len: int = 10) -> bool:
    n = tbl.rawlen()
    if n < min_len:
        return False
    for i in range(1, min(n, 20) + 1):
        v = tbl.rawget(i)
        if type(v) is not int and not (type(v) is float and v.is_integer()):
            return False
    return True


def _is_handler_array(tbl: LuaTable, min_len: int = 25) -> bool:
    n = tbl.rawlen()
    if n < min_len:
        return False
    fn_cnt = 0
    for i in range(1, min(n, 30) + 1):
        v = tbl.rawget(i)
        if type(v) is LuaClosure and len(v.params) == 2:
            fn_cnt += 1
    return fn_cnt >= min(n, 20)


def _read_ds_word(ds: LuaTable | LuaBuffer, q: int) -> int:
    if type(ds) is LuaBuffer:
        return struct.unpack_from("<I", ds.data, (q - 1) * 4)[0]
    return int(ds.rawget(q))


def _resolve_expr_in_env(
    expr_str: str,
    vm_env: dict[str, Any],
    extra_envs: list[dict[str, Any]] | None = None,
) -> Any:
    if not expr_str:
        return None
    s = expr_str.strip()
    m = re.fullmatch(r"([A-Za-z_]\w*)((?:\[\d+\])*)", s)
    if not m:
        return None
    base_name = m.group(1)
    idxs = [int(x) for x in re.findall(r"\[(\d+)\]", m.group(2))]
    cur: Any = None
    found = False
    for env_dict in [vm_env, *(extra_envs or ())]:
        if base_name in env_dict:
            cell = env_dict[base_name]
            cur = cell[0] if type(cell) is list else cell
            found = True
            break
    if not found:
        return None
    for idx in idxs:
        if type(cur) is LuaTable:
            cur = cur.rawget(idx)
        else:
            return None
    return cur


def _discover_vm_objects(
    vm: MiniLua,
    vm_env: dict[str, Any],
    state: LuaTable,
    step_fn: LuaClosure,
    proto_layout: dict[str, int],
    st_param: str,
) -> dict[str, Any]:
    """Auto-discover handler array, dispatch table, protos, jmp table, and helpers."""
    info: dict[str, Any] = {}
    ps_idx = proto_layout["ps"]
    cs_idx = proto_layout["cs"]
    ds_idx = proto_layout["ds"]
    p7_idx = proto_layout["p7"]

    # 1. Handler table (`_5_3` / `Ii2` / `o`): largest array of >=25 2-arg closures
    best_handlers: tuple[int, str, LuaTable] | None = None
    for name, cell in vm_env.items():
        val = cell[0] if type(cell) is list else cell
        if type(val) is LuaTable and _is_handler_array(val, min_len=25):
            sz = val.rawlen()
            if best_handlers is None or sz > best_handlers[0]:
                best_handlers = (sz, name, val)
    if best_handlers is None:
        raise RuntimeError("Could not locate Nerix VM handler table in scope")
    _, handlers_name, handlers_tbl = best_handlers
    info["handlers_name"] = handlers_name
    info["handlers_tbl"] = handlers_tbl

    handler_ids = {
        id(handlers_tbl.rawget(i)): i for i in range(1, handlers_tbl.rawlen() + 1)
    }

    # Gather extra lexical environments from handler closures (e.g. factory `Q -> Z` in V1.0.5)
    extra_envs: list[dict[str, Any]] = []
    seen_env_ids: set[int] = {id(vm_env)}
    for hid in range(1, min(handlers_tbl.rawlen(), 5) + 1):
        h = handlers_tbl.rawget(hid)
        if type(h) is LuaClosure and h.env:
            for fr in reversed(h.env):
                if id(fr) not in seen_env_ids:
                    seen_env_ids.add(id(fr))
                    extra_envs.append(fr)

    # Expand search candidates to include top-level `vm_env` bindings plus any numeric master
    # VM state table (`Z[...]`, aliased in factory handlers as `Q[...]`).
    scope_candidates: list[tuple[str, Any]] = []
    factory_alias_for_tbl: dict[int, str] = {}
    for env_dict in extra_envs:
        for k, cell in env_dict.items():
            v = cell[0] if type(cell) is list else cell
            if type(v) is LuaTable:
                factory_alias_for_tbl[id(v)] = k

    for name, cell in vm_env.items():
        val = cell[0] if type(cell) is list else cell
        scope_candidates.append((name, val))
        if type(val) is LuaTable and val is not handlers_tbl and not _is_int_array(val, min_len=10):
            prefix = factory_alias_for_tbl.get(id(val), name)
            # Only inspect numeric-keyed containers carrying sub-tables/closures (like V1.0.5 `Z`)
            if any(type(k) is int and type(sub) is LuaTable for k, sub in val.iter_pairs()):
                for k, sub in val.iter_pairs():
                    if type(k) is int:
                        scope_candidates.append((f"{prefix}[{k}]", sub))
                        if prefix != name:
                            scope_candidates.append((f"{name}[{k}]", sub))

    info["extra_envs"] = extra_envs

    # 2. Dispatch map table (`_822` / `O8o` / `Z[37]`): array whose entries index to handler functions
    for name, val in scope_candidates:
        if type(val) is LuaTable and val is not handlers_tbl and val.rawlen() >= 1:
            e1 = val.rawget(1)
            if type(e1) is LuaTable:
                try:
                    probe = vm.get_tbl(e1, 1)
                except Exception:
                    probe = None
                if id(probe) in handler_ids:
                    info["dispatch_map_name"] = name
                    info["dispatch_map_tbl"] = val
                    break
    if "dispatch_map_tbl" not in info:
        raise RuntimeError("Could not locate Nerix VM proto dispatch table in scope")

    # 3. Protos table (`_2l9` / `i42` / `Z[71]`): array of proto descriptors `[ps_idx]=ps, [ds_idx]=ds`
    for name, val in scope_candidates:
        if type(val) is LuaTable and val.rawlen() >= 1:
            e1 = val.rawget(1)
            if (
                type(e1) is LuaTable
                and type(e1.rawget(ps_idx)) is LuaTable
                and type(e1.rawget(ds_idx)) in (LuaTable, LuaBuffer)
            ):
                info["protos_name"] = name
                info["protos_tbl"] = val
                break
    if "protos_tbl" not in info:
        raise RuntimeError("Could not locate Nerix VM prototypes table in scope")

    # 4. Collect helper function tables (`I2` / `i3` / `Q[18]`) and candidate int arrays (`l156` / `Q[40]`)
    helper_tbls: list[tuple[str, LuaTable]] = []
    int_arrays: list[tuple[str, LuaTable]] = []
    int_scalars: dict[str, int] = {}
    seen_helper_ids: set[int] = set()
    for name, val in scope_candidates:
        if type(val) is LuaTable:
            n = val.rawlen()
            # Helper tables may have sparse numeric indices (e.g. `Z[18][2]`, `Z[18][193]`)
            has_closures = any(type(sub) is LuaClosure for _, sub in val.iter_pairs())
            if val is not handlers_tbl and has_closures and id(val) not in seen_helper_ids:
                if n >= 5 or sum(1 for _, sub in val.iter_pairs() if type(sub) is LuaClosure) >= 3:
                    seen_helper_ids.add(id(val))
                    helper_tbls.append((name, val))
            elif _is_int_array(val, min_len=20):
                int_arrays.append((name, val))
        elif type(val) is int and val > 10:
            int_scalars[name] = val

    info["helper_tbls"] = helper_tbls

    # Inspect state fields by runtime types + AST usage voting across handlers
    stack_cands: Counter[str] = Counter()
    sp_cands: Counter[str] = Counter()
    insn_cands: Counter[str] = Counter()
    locals_cands: Counter[str] = Counter()
    upv_cands: Counter[str] = Counter()
    pc_cands: Counter[str] = Counter()
    proto_cands: Counter[str] = Counter()
    kdec_cands: Counter[str] = Counter()
    prng_cands: Counter[str] = Counter()
    jmp_tbl_cands: Counter[str] = Counter()
    jmp_mod_cands: Counter[str] = Counter()

    known_upvals = set(vm_env.keys())
    for extra_env in extra_envs:
        known_upvals.update(extra_env.keys())

    # Map runtime types on state object
    state_tables = {k for k, v in state.map.items() if type(v) is LuaTable}
    proto_field_name = ""
    proto_tbl_obj: LuaTable | None = None
    for k, v in state.map.items():
        if (
            type(v) is LuaTable
            and type(v.rawget(ps_idx)) is LuaTable
            and type(v.rawget(ds_idx)) in (LuaTable, LuaBuffer)
        ):
            proto_field_name = k
            proto_tbl_obj = v
            break

    kblob_field = ""
    if proto_tbl_obj is not None:
        cs_obj = proto_tbl_obj.rawget(cs_idx)
        for k, v in state.map.items():
            if v is cs_obj:
                kblob_field = k
                break
    if not kblob_field:
        for k, v in state.map.items():
            if k != proto_field_name and type(v) is LuaTable:
                e1 = v.rawget(1)
                if type(e1) is LuaTable and e1.rawlen() >= 2 and type(e1.rawget(1)) is int:
                    kblob_field = k
                    break

    # Identify `stack`, `sp`, `locals`, `upvals`, `insn`, `pc`, `mret`, `mret_count`, `ret_var`, `ret_count_var`
    all_sliced: list[tuple[int, str, str]] = []
    _br = r"(?:[^\[\]]|\[[^\[\]]*\])+"
    for hid in range(1, handlers_tbl.rawlen() + 1):
        h = handlers_tbl.rawget(hid)
        if type(h) is not LuaClosure:
            continue
        sb, hp = slice_handler_body(h.func_body, known_upvals=known_upvals)
        ssrc = _fmt_node(sb)
        all_sliced.append((hid, hp, ssrc))
        st_re = re.escape(hp)

        # Stack `[sp] = nil` / `SP = SP + 1` / `SP = SP - 1`
        for m in re.finditer(rf"\b{st_re}\.(\w+)\[{st_re}\.(\w+)\]", ssrc):
            stack_cands[m.group(1)] += 1
            sp_cands[m.group(2)] += 1
        for m in re.finditer(rf"\b{st_re}\.(\w+)\s*=\s*{st_re}\.\1\s*[+\-]\s*1", ssrc):
            sp_cands[m.group(1)] += 2

        # INSN field: `hp.<field>[2]` / `[3]` / `[4]`
        for m in re.finditer(rf"\b{st_re}\.(\w+)\[[1234]\]", ssrc):
            fn = m.group(1)
            if fn in state_tables or state.rawget(fn) is not None or state.rawget(fn) is None:
                insn_cands[fn] += 1

        # Locals: `hp.<field>[hp.<insn>[k]] = { ... }` or `[1] = ...` (boxed locals)
        for m in re.finditer(rf"\b{st_re}\.(\w+)\[{_br}\]\[1\]\s*=", ssrc):
            upv_cands[m.group(1)] += 1
        for m in re.finditer(rf"\b{st_re}\.(\w+)\[{_br}\]\s*=\s*\{{", ssrc):
            locals_cands[m.group(1)] += 2
        # Plus numeric loop bounds `hp.<field>[... + 3]` (weight 15 so NEWTABLE `{}` never outvotes FORPREP)
        for m in re.finditer(rf"\b{st_re}\.(\w+)\[{_br}\+\s*3\]", ssrc):
            locals_cands[m.group(1)] += 15

        # Jumps: `return <jmptbl>[(<expr> - <prng>(...)) % <mod>]`
        for m in re.finditer(
            rf"(?:return\s+|{st_re}\.(\w+)\s*=\s*)([A-Za-z_]\w*(?:\[\d+\])*)\[\((?:[^-\n]+)-\s*([A-Za-z_]\w*(?:\[\d+\])*)\(\d+,\s*[^)]+\)\)\s*%\s*([A-Za-z_0-9]+(?:\[\d+\])*)\]",
            ssrc,
        ):
            if m.group(1):
                pc_cands[m.group(1)] += 2
            jmp_tbl_cands[m.group(2)] += 2
            prng_cands[m.group(3)] += 2
            mod_expr = m.group(4)
            mod_resolved = _resolve_expr_in_env(mod_expr, vm_env, extra_envs)
            if mod_expr in int_scalars or type(mod_resolved) is int:
                jmp_mod_cands[mod_expr] += 2

        # Constant decode calls: `kdec(var, hp)` inside handlers with `%`
        for m in re.finditer(rf"([A-Za-z_]\w*(?:\[\d+\])*)\([A-Za-z_]\w*,\s*{st_re}\)", ssrc):
            kdec_cands[m.group(1)] += 1

        # Proto table mutations in DECRYPT_TAIL
        for m in re.finditer(rf"\b{st_re}\.(\w+)\[(?:{ps_idx}|{p7_idx}|{ds_idx})\]", ssrc):
            proto_cands[m.group(1)] += 2

    if not proto_field_name and proto_cands:
        proto_field_name = proto_cands.most_common(1)[0][0]

    # Pick strongest non-colliding winners
    stack_field = stack_cands.most_common(1)[0][0] if stack_cands else ""
    sp_field = sp_cands.most_common(1)[0][0] if sp_cands else ""
    insn_field = insn_cands.most_common(1)[0][0] if insn_cands else ""
    locals_field = next((c for c, _ in locals_cands.most_common() if c != stack_field), "")
    pc_field = pc_cands.most_common(1)[0][0] if pc_cands else ""

    # Separate `upvals` from `locals` (`locals` already chosen cleanly from `+ 3` / `= { ... }`)
    upvals_field = ""
    for cand, _ in upv_cands.most_common():
        if cand != locals_field and cand != stack_field:
            upvals_field = cand
            break
    if not upvals_field:
        # Fallback: look for any handler reading `[1]` on a field != locals_field/stack_field/insn_field
        for _, hp, ssrc in all_sliced:
            for m in re.finditer(rf"\b{re.escape(hp)}\.(\w+)\[{_br}\]\[1\]", ssrc):
                c = m.group(1)
                if c not in (locals_field, stack_field, insn_field, proto_field_name):
                    upvals_field = c
                    break
            if upvals_field:
                break

    # Refine `step_src` for runtime `insn`, `mret`, `ret` fields
    step_src = _fmt_node(fold_const_arith(step_fn.func_body))
    info["step_src"] = step_src

    # Discover `mret` & `mret_count` from TFORLOOP (`#` / `1, ...` unpack) or CALL handlers (`(function(...) ... end)`)
    mret_field = ""
    mret_count_field = ""
    for _, hp, ssrc in all_sliced:
        if "(function(...)" in ssrc:
            st_re = re.escape(hp)
            m_mc = re.search(rf"\b{st_re}\.(\w+)\s*=\s*\w+\s*\n\s*{st_re}\.(\w+)\s*=\s*\w+", ssrc)
            if m_mc:
                f1, f2 = m_mc.group(1), m_mc.group(2)
                if f1 not in (stack_field, sp_field, locals_field, upvals_field, insn_field):
                    mret_field, mret_count_field = f1, f2
                    break

    # Discover `ret_var` and `ret_count_var` from RETURN / TAILCALL handlers (`RETVAL = ... ; RETCNT = ...` NOT equal to mret/mret_count)
    ret_var = ""
    ret_count_var = ""
    for _, hp, ssrc in all_sliced:
        if mret_field and mret_count_field:
            st_re = re.escape(hp)
            # `RETURN_ZERO_MVAR`: `hp.RET = hp.MRET ; hp.RETCNT = hp.NMRET`
            m_rz = re.search(
                rf"\b{st_re}\.(\w+)\s*=\s*{st_re}\.{re.escape(mret_field)}\s*\n\s*{st_re}\.(\w+)\s*=\s*{st_re}\.{re.escape(mret_count_field)}",
                ssrc,
            )
            if m_rz:
                ret_var, ret_count_var = m_rz.group(1), m_rz.group(2)
                break

    if not ret_var:
        for _, hp, ssrc in all_sliced:
            if "table.move" in ssrc and "(function(...)" not in ssrc:
                st_re = re.escape(hp)
                m_rv = re.search(rf"\b{st_re}\.(\w+)\s*=\s*\w+\s*\n\s*{st_re}\.(\w+)\s*=", ssrc)
                if m_rv:
                    f1, f2 = m_rv.group(1), m_rv.group(2)
                    if f1 not in (mret_field, stack_field, locals_field):
                        ret_var, ret_count_var = f1, f2
                        break

    kdec_expr = kdec_cands.most_common(1)[0][0] if kdec_cands else ""
    prng_expr = prng_cands.most_common(1)[0][0] if prng_cands else ""
    jmp_tbl_name = jmp_tbl_cands.most_common(1)[0][0] if jmp_tbl_cands else ""
    jmp_mod_var = jmp_mod_cands.most_common(1)[0][0] if jmp_mod_cands else ""

    if not jmp_tbl_name and int_arrays:
        # Fallback: largest int array > 100 entries with values <= n_insns
        int_arrays.sort(key=lambda kv: kv[1].rawlen(), reverse=True)
        jmp_tbl_name = int_arrays[0][0]

    # Discover `globals_var` (`_G` / `IlI3` / `O99` / `Q[48]`)
    globals_var = ""
    for _, hp, ssrc in all_sliced:
        if kdec_expr and kdec_expr in ssrc and "=" in ssrc and "+" not in ssrc.splitlines()[-1]:
            st_re = re.escape(hp)
            mg = re.search(rf"^\s*([A-Za-z_]\w*(?:\[\d+\])*)\[{_br}\]\s*=\s*{st_re}\.", ssrc, re.MULTILINE)
            if mg and _resolve_expr_in_env(mg.group(1), vm_env, extra_envs) is not None:
                globals_var = mg.group(1)
                break
    if not globals_var:
        for _, hp, ssrc in all_sliced:
            if kdec_expr and kdec_expr in ssrc:
                mg = re.search(rf"\b([A-Za-z_]\w*(?:\[\d+\])*)\[{_br}\]\s*=\s*{re.escape(hp)}\.", ssrc)
                if mg and _resolve_expr_in_env(mg.group(1), vm_env, extra_envs) is not None:
                    globals_var = mg.group(1)
                    break
    if not globals_var:
        for _, _hp, ssrc in all_sliced:
            if kdec_expr and kdec_expr in ssrc:
                mg = re.search(r"\band\s+\w+\(\)\s+or\s+([A-Za-z_]\w*(?:\[\d+\])*)\[", ssrc)
                if mg and _resolve_expr_in_env(mg.group(1), vm_env, extra_envs) is not None:
                    globals_var = mg.group(1)
                    break

    # Discover `pi` and `kcache` by inspecting `kdec` AST body!
    pi_field = ""
    kcache_field = ""
    kdec_fn = _resolve_expr_in_env(kdec_expr, vm_env, extra_envs)
    if type(kdec_fn) is LuaClosure:
        ksrc = _fmt_node(fold_const_arith(kdec_fn.func_body))
        kp = kdec_fn.params[1] if len(kdec_fn.params) >= 2 else "st"
        for m in re.finditer(rf"\b{re.escape(kp)}\.(\w+)\b", ksrc):
            fn = m.group(1)
            if fn == kblob_field:
                continue
            val = state.rawget(fn)
            if type(val) is int:
                pi_field = fn
            elif type(val) is LuaTable:
                kcache_field = fn

    # Extract decoder formula snippet from first LOADK handler AST
    loadk_src = ""
    for _, _, ssrc in all_sliced:
        if kdec_expr and kdec_expr in ssrc and (not globals_var or globals_var not in ssrc) and "%" in ssrc:
            loadk_src = ssrc
            break

    # Discover `dispatch_fn` first (`protos_name` + `dispatch_map_name`), then `closure_fn`
    protos_name = info["protos_name"]
    dmap_name = info["dispatch_map_name"]
    protos_tbl_obj = info["protos_tbl"]
    dmap_tbl_obj = info["dispatch_map_tbl"]
    dispatch_fn = None
    dispatch_expr = ""
    protos_aliases = {protos_name}
    dmap_aliases = {dmap_name}
    for cand_name, cand_val in scope_candidates:
        if cand_val is protos_tbl_obj:
            protos_aliases.add(cand_name)
        if cand_val is dmap_tbl_obj:
            dmap_aliases.add(cand_name)

    for name, cell in vm_env.items():
        val = cell[0] if type(cell) is list else cell
        if type(val) is LuaClosure and len(val.params) >= 2:
            bsrc = _fmt_node(fold_const_arith(val.func_body))
            if any(pa in bsrc for pa in protos_aliases) and any(da in bsrc for da in dmap_aliases):
                dispatch_fn = val
                dispatch_expr = name
                break
    if type(dispatch_fn) is not LuaClosure:
        for name, tbl in helper_tbls:
            for k, fn in tbl.iter_pairs():
                if type(fn) is LuaClosure and len(fn.params) >= 2:
                    bsrc = _fmt_node(fold_const_arith(fn.func_body))
                    if any(pa in bsrc for pa in protos_aliases) and any(da in bsrc for da in dmap_aliases):
                        dispatch_fn = fn
                        dispatch_expr = f"{name}[{k}]"
                        break
            if type(dispatch_fn) is LuaClosure:
                break

    closure_fn_expr = ""
    for _, _, ssrc in all_sliced:
        mcl = re.search(r"=\s*([A-Za-z_]\w*(?:\[\d+\])*)\(\w+\[2\],\s*\w+\)", ssrc)
        if mcl and mcl.group(1) not in (prng_expr, kdec_expr):
            closure_fn_expr = mcl.group(1)
            break
    if not closure_fn_expr:
        for _, hp, ssrc in all_sliced:
            mcl = re.search(
                rf"=\s*([A-Za-z_]\w*(?:\[\d+\])*)\({re.escape(hp)}\.{re.escape(insn_field)}\[2\],\s*\w+\)",
                ssrc,
            )
            if mcl and mcl.group(1) not in (prng_expr, kdec_expr):
                closure_fn_expr = mcl.group(1)
                break
    if not closure_fn_expr:
        # Match 2-arg closure builders calling `dispatch_fn` (or returning vararg trampoline)
        cand_closure_exprs: list[str] = []
        dispatch_aliases = {dispatch_expr} if dispatch_expr else set()
        if type(dispatch_fn) is LuaClosure:
            for cname, cval in scope_candidates:
                if cval is dispatch_fn:
                    dispatch_aliases.add(cname)
        for name, cell in vm_env.items():
            val = cell[0] if type(cell) is list else cell
            if type(val) is LuaClosure and len(val.params) == 2:
                bsrc = _fmt_node(fold_const_arith(val.func_body))
                if "return function(...)" in bsrc and (not dispatch_aliases or any(da in bsrc for da in dispatch_aliases)):
                    cand_closure_exprs.append(name)
        for name, tbl in helper_tbls:
            for k, fn in tbl.iter_pairs():
                if type(fn) is LuaClosure and len(fn.params) == 2:
                    bsrc = _fmt_node(fold_const_arith(fn.func_body))
                    if "return function(...)" in bsrc and (not dispatch_aliases or any(da in bsrc for da in dispatch_aliases)):
                        cand_closure_exprs.append(f"{name}[{k}]")
        for cand_name, cand_val in scope_candidates:
            if type(cand_val) is LuaClosure and len(cand_val.params) == 2 and cand_name not in cand_closure_exprs:
                bsrc = _fmt_node(fold_const_arith(cand_val.func_body))
                if "return function(...)" in bsrc and (not dispatch_aliases or any(da in bsrc for da in dispatch_aliases)):
                    cand_closure_exprs.append(cand_name)
        for cand in cand_closure_exprs:
            if any(f"= {cand}(" in ssrc for _, _, ssrc in all_sliced):
                closure_fn_expr = cand
                break

    closure_fn = _resolve_expr_in_env(closure_fn_expr, vm_env, extra_envs)
    if type(dispatch_fn) is not LuaClosure and type(closure_fn) is LuaClosure:
        csrc = _fmt_node(fold_const_arith(closure_fn.func_body))
        md = re.search(rf"([A-Za-z_]\w*(?:\[\d+\])*)\(\s*{re.escape(closure_fn.params[0])}\s*,", csrc)
        if md:
            dispatch_fn = _resolve_expr_in_env(md.group(1), vm_env, extra_envs)

    # Build optional `string_map` from helper string decryptors inside handlers (e.g. 'next')
    string_map: dict[tuple[Any, ...], str] = {}
    for _, _, ssrc in all_sliced:
        for m in re.finditer(r"\b([A-Za-z_]\w*(?:\[\d+\])+)\((\d+),\s*(\d+)\)", ssrc):
            expr_str = m.group(1)
            if expr_str in (prng_expr, kdec_expr, closure_fn_expr):
                continue
            fn = _resolve_expr_in_env(expr_str, vm_env, extra_envs)
            if type(fn) is LuaClosure:
                a1, a2 = int(m.group(2)), int(m.group(3))
                if (a1, a2) not in string_map:
                    try:
                        res = vm.call(fn, [a1, a2])
                        if type(res) is str:
                            string_map[(a1, a2)] = res
                    except Exception:
                        pass

    schema = VMFieldSchema(
        state_param=st_param,
        stack=stack_field,
        sp=sp_field,
        locals=locals_field,
        upvals=upvals_field,
        insn=insn_field,
        pc=pc_field,
        proto=proto_field_name,
        mret=mret_field,
        mret_count=mret_count_field,
        kblob=kblob_field,
        pi=pi_field,
        kcache=kcache_field,
        ret_var=ret_var,
        ret_count_var=ret_count_var,
        kdec_fn=kdec_expr,
        prng_fn=prng_expr,
        jmp_tbl=jmp_tbl_name,
        protos_tbl=info["protos_name"],
        globals_var=globals_var,
        closure_fn=closure_fn_expr,
        string_map=string_map or None,
    )

    info["schema"] = schema
    info["known_upvals"] = known_upvals
    info["kdec_fn"] = kdec_fn
    info["prng_fn"] = _resolve_expr_in_env(prng_expr, vm_env, extra_envs)
    info["dispatch_fn"] = dispatch_fn
    info["jmp_tbl"] = _resolve_expr_in_env(jmp_tbl_name, vm_env, extra_envs)
    jmp_mod_resolved = _resolve_expr_in_env(jmp_mod_var, vm_env, extra_envs)
    info["jmp_mod"] = (
        int(jmp_mod_var)
        if jmp_mod_var.isdigit()
        else int(jmp_mod_resolved)
    )
    info["loadk_src"] = loadk_src
    return info


def _find_v109_boot_upv(exec_fn: LuaClosure) -> tuple[str, LuaTable]:
    """Locate the multi-namespace root table (`w[ns][key]`) in V1.0.9 exec_fn env."""
    for fr in reversed(exec_fn.env):
        for name, cell in fr.items():
            val = cell[0] if type(cell) is list else cell
            if type(val) is LuaTable and val.rawlen() == 0 and len(val.map) >= 2:
                ns_tbls = [v for k, v in val.map.items() if type(k) is int and type(v) is LuaTable]
                if len(ns_tbls) >= 2 and sum(len(t.map) for t in ns_tbls) >= 10:
                    return name, val
    raise RuntimeError("Could not locate Nerix V1.0.9 namespace root table")


def _discover_v109_objects(
    vm: MiniLua,
    exec_fn: LuaClosure,
    state: LuaTable,
    proto_layout: dict[str, int],
    st_param: str,
) -> dict[str, Any]:
    """Auto-discover V1.0.9 VM tables, per-op dispatch proxies, and field schema."""
    boot_upv_name, boot_upv_tbl = _find_v109_boot_upv(exec_fn)
    ps_idx = proto_layout["ps"]
    pn_idx = proto_layout["pn"]
    ds_idx = proto_layout["ds"]
    p7_idx = proto_layout["p7"]

    scope_candidates: list[tuple[str, Any]] = []
    vm_env_map: dict[str, Any] = {boot_upv_name: boot_upv_tbl}
    for ns, ns_tbl in boot_upv_tbl.iter_pairs():
        if type(ns_tbl) is LuaTable:
            for key, sub in ns_tbl.iter_pairs():
                scope_candidates.append((f"{boot_upv_name}[{ns}][{key}]", sub))

    protos_tbl: LuaTable | None = None
    protos_name = ""
    for cname, val in scope_candidates:
        if type(val) is LuaTable and val.rawlen() >= 1:
            e1 = val.rawget(1)
            if (
                type(e1) is LuaTable
                and type(e1.rawget(ps_idx)) is LuaTable
                and type(e1.rawget(ds_idx)) in (LuaTable, LuaBuffer)
                and type(e1.rawget(pn_idx)) is int
            ):
                protos_tbl = val
                protos_name = cname
                break
    if protos_tbl is None:
        raise RuntimeError("Could not locate Nerix V1.0.9 prototypes table")

    n_protos = protos_tbl.rawlen()
    dmap_tbl: LuaTable | None = None
    dmap_name = ""
    h_key: Any = None
    d_key: Any = None
    for cname, val in scope_candidates:
        if type(val) is LuaTable and val is not protos_tbl and val.rawlen() == n_protos:
            e1 = val.rawget(1)
            if type(e1) is LuaTable:
                try:
                    probe = vm.get_tbl(e1, 1)
                except Exception:
                    probe = None
                if type(probe) is LuaTable:
                    hk = None
                    dk = None
                    for pk, pv in probe.iter_pairs():
                        if type(pv) is LuaClosure and len(pv.params) == 3:
                            hk = pk
                        elif type(pv) is LuaTable and pv.rawlen() == 5:
                            dk = pk
                    if hk is not None and dk is not None:
                        dmap_tbl = val
                        dmap_name = cname
                        h_key = hk
                        d_key = dk
                        break
    if dmap_tbl is None:
        raise RuntimeError("Could not locate Nerix V1.0.9 dispatch proxy table")

    # Discover state fields directly from `exec_fn` AST
    exec_src = _fmt_node(fold_const_arith(exec_fn.func_body))
    m_st_decl = re.search(r"local\s+(\w+)\s*=\s*\{[^}]*\}", exec_src)
    ex_st = m_st_decl.group(1) if m_st_decl else "t"
    ex_re = re.escape(ex_st)

    def _exec_field(pat: str) -> str:
        m = re.search(pat, exec_src)
        return m.group(1) if m else ""

    pi_field = _exec_field(rf"\b{ex_re}\.(\w+)\s*=\s*{re.escape(exec_fn.params[0])}\b")
    proto_field = _exec_field(rf"\b{ex_re}\.(\w+)\s*=\s*\w+\s*\n\s*if\s+\w+\[\d+\]\s*==\s*nil")
    if not proto_field:
        for k, v in state.iter_pairs():
            if type(v) is LuaTable and type(v.rawget(ps_idx)) is LuaTable and type(v.rawget(ds_idx)) in (LuaTable, LuaBuffer):
                proto_field = str(k)
                break
    kwords_field = _exec_field(rf"\b{ex_re}\.(\w+)\s*=\s*\w+\s*\n\s*{ex_re}\.\w+\s*=\s*\{{\}}\s*\n\s*{ex_re}\.\w+\s*=\s*\{{\}}")
    if not kwords_field:
        kwords_field = _exec_field(rf"local\s+\w+\s*=\s*{ex_re}\.(\w+)\s*\n\s*{ex_re}\.\w+\s*=\s*1\b")
    insn_field = _exec_field(rf"\b{ex_re}\.(\w+)\[5\]\s*=")
    if not insn_field:
        insn_field = _exec_field(rf"local\s+\w+\s*=\s*{ex_re}\.(\w+)\s*\n\s*\w+\[[1-5]\]\s*=")
    if not insn_field:
        insn_field = _exec_field(rf"\b{ex_re}\.(\w+)\[1\]")
    ki_field = _exec_field(rf"\b{ex_re}\.(\w+)\s*=\s*(?:{ex_re}\.{re.escape(insn_field)}|\w+)\[5\]") if insn_field else ""
    if not ki_field:
        ki_field = _exec_field(rf"\b{ex_re}\.(\w+)\s*=\s*\w+\[5\]")
    q_field = _exec_field(rf"\b{ex_re}\.(\w+)\s*=\s*{ex_re}\.(\w+)\s*\n\s*{ex_re}\.\2\s*=\s*{ex_re}\.\2\s*\+")
    vararg_tbl = _exec_field(rf"\b{ex_re}\.(\w+)\s*=\s*\w+\s*\n\s*{ex_re}\.(\w+)\s*=\s*\w+\s*\n\s*end\s*\n\s*local\s+\w+\s*=")
    vararg_cnt = ""
    if vararg_tbl:
        m_vc = re.search(rf"\b{ex_re}\.{re.escape(vararg_tbl)}\s*=\s*\w+\s*\n\s*{ex_re}\.(\w+)\s*=", exec_src)
        if m_vc:
            vararg_cnt = m_vc.group(1)

    # Scan unique handler closures from `dmap_tbl[1]` (op = 0..255)
    hmap1 = dmap_tbl.rawget(1)
    sample_handlers: dict[int, tuple[LuaClosure, tuple[int, ...]]] = {}
    for op in range(256):
        try:
            entry = vm.get_tbl(hmap1, op + 1)
        except Exception:
            entry = None
        if type(entry) is not LuaTable:
            if op >= 192:
                break
            continue
        h_fn = entry.rawget(h_key)
        d_tbl = entry.rawget(d_key)
        if type(h_fn) is LuaClosure and type(d_tbl) is LuaTable:
            if id(h_fn) not in sample_handlers:
                d_tup = tuple(int(d_tbl.rawget(i)) for i in range(1, 6))
                sample_handlers[id(h_fn)] = (h_fn, d_tup)

    def _factory_upv_for(h_fn: LuaClosure) -> str:
        if h_fn.env:
            for k, cell in h_fn.env[-1].items():
                v = cell[0] if type(cell) is list else cell
                if v is boot_upv_tbl:
                    return k
        return boot_upv_name

    # Slice sample handlers and vote on state/runtime schema
    all_sliced: list[tuple[LuaClosure, tuple[int, ...], str, str]] = []
    stack_cands: Counter[str] = Counter()
    sp_cands: Counter[str] = Counter()
    locals_cands: Counter[str] = Counter()
    upv_cands: Counter[str] = Counter()
    kdec_cands: Counter[str] = Counter()
    tok_cands: Counter[str] = Counter()
    kpool_cands: Counter[str] = Counter()
    prng_cands: Counter[str] = Counter()
    jmp_tbl_cands: Counter[str] = Counter()
    jmp_mod_cands: Counter[str] = Counter()

    _br = r"(?:[^\[\]]|\[[^\[\]]*\])+"
    for h_fn, d_tup in sample_handlers.values():
        f_upv = _factory_upv_for(h_fn)
        sb, hp = slice_handler_body(h_fn.func_body, known_upvals={boot_upv_name, f_upv})
        ssrc = _fmt_node(sb)
        if f_upv != boot_upv_name:
            ssrc = re.sub(rf"\b{re.escape(f_upv)}(?=\[)", boot_upv_name, ssrc)
        # Apply D permutation to INSN[1..5] for easier LOADK/JMP inspection
        insn_p = h_fn.params[2]
        ssrc_norm = ssrc
        m_ia = re.search(rf"(?m)^[ \t]*local\s+([A-Za-z_]\w*)\s*=\s*{re.escape(insn_p)}\s*$", ssrc_norm)
        if m_ia:
            ssrc_norm = re.sub(rf"(?<!\.)\b{re.escape(m_ia.group(1))}(?=\[)", "INSN", ssrc_norm)
        ssrc_norm = re.sub(rf"(?<!\.)\b{re.escape(insn_p)}(?=\[)", "INSN", ssrc_norm)
        pmap = {idx: i_sl for i_sl, idx in enumerate(d_tup, 1)}
        ssrc_norm = re.sub(
            r"\bINSN\[(\d+)\]",
            lambda m: f"INSN[{pmap[int(m.group(1))]}]" if int(m.group(1)) in pmap else m.group(0),
            ssrc_norm,
        )
        all_sliced.append((h_fn, d_tup, hp, ssrc_norm))
        st_re = re.escape(hp)

        for m in re.finditer(rf"\b{st_re}\.(\w+)\[{st_re}\.(\w+)\]", ssrc_norm):
            stack_cands[m.group(1)] += 1
            sp_cands[m.group(2)] += 1
        for m in re.finditer(rf"\b{st_re}\.(\w+)\s*=\s*{st_re}\.\1\s*[+\-]\s*1", ssrc_norm):
            sp_cands[m.group(1)] += 2
        for m in re.finditer(rf"\b{st_re}\.(\w+)\[{_br}\]\[1\]\s*=", ssrc_norm):
            upv_cands[m.group(1)] += 1
        for m in re.finditer(rf"\b{st_re}\.(\w+)\[{_br}\]\s*=\s*\{{", ssrc_norm):
            locals_cands[m.group(1)] += 2
        for m in re.finditer(rf"\b{st_re}\.(\w+)\[{_br}\+\s*3\]", ssrc_norm):
            locals_cands[m.group(1)] += 15
        for m in re.finditer(
            rf"([A-Za-z_]\w*(?:\[\d+\])*)\(\s*\w+\s*,\s*{st_re}\s*,\s*([A-Za-z_]\w*(?:\[\d+\])*)\(\s*{st_re}\s*,\s*\w+\s*\)\s*\)",
            ssrc_norm,
        ):
            kdec_cands[m.group(1)] += 1
            tok_cands[m.group(2)] += 1
        for m in re.finditer(r"1\s*\+\s*\w+\s*%\s*#([A-Za-z_]\w*(?:\[\d+\])*)", ssrc_norm):
            kpool_cands[m.group(1)] += 1
        if "bxor" not in ssrc_norm and "return " in ssrc_norm and len(ssrc_norm.splitlines()) <= 12:
            m_jmp = re.search(
                r"\(\s*[^-\n]+-\s*([A-Za-z_]\w*(?:\[\d+\])+)\(\d+,\s*[^)]+\)\)\s*%\s*([A-Za-z_0-9]+(?:\[\d+\])*)",
                ssrc_norm,
            )
            if m_jmp:
                prng_cands[m_jmp.group(1)] += 2
                jmp_mod_cands[m_jmp.group(2)] += 2
                mj_t = re.search(
                    r"(?:return\s+|local\s+\w+\s*=\s*)([A-Za-z_]\w*(?:\[\d+\])+)\[",
                    ssrc_norm,
                )
                if mj_t:
                    jmp_tbl_cands[mj_t.group(1)] += 2

    stack_field = stack_cands.most_common(1)[0][0] if stack_cands else ""
    sp_field = sp_cands.most_common(1)[0][0] if sp_cands else ""
    locals_field = next((c for c, _ in locals_cands.most_common() if c != stack_field), "")
    upvals_field = ""
    for cand, _ in upv_cands.most_common():
        if cand not in (locals_field, stack_field):
            upvals_field = cand
            break
    if not upvals_field:
        for _, _, hp, ssrc in all_sliced:
            for m in re.finditer(rf"\b{re.escape(hp)}\.(\w+)\[{_br}\]\[1\]", ssrc):
                c = m.group(1)
                if c not in (locals_field, stack_field, proto_field):
                    upvals_field = c
                    break
            if upvals_field:
                break

    mret_field = ""
    mret_count_field = ""
    for _, _, hp, ssrc in all_sliced:
        if "(function(...)" in ssrc:
            st_re = re.escape(hp)
            m_mc = re.search(rf"\b{st_re}\.(\w+)\s*=\s*\w+\s*\n\s*{st_re}\.(\w+)\s*=\s*\w+", ssrc)
            if m_mc and m_mc.group(1) not in (stack_field, sp_field, locals_field, upvals_field):
                mret_field, mret_count_field = m_mc.group(1), m_mc.group(2)
                break

    ret_var = ""
    ret_count_var = ""
    for _, _, hp, ssrc in all_sliced:
        if mret_field and mret_count_field:
            st_re = re.escape(hp)
            m_rz = re.search(
                rf"\b{st_re}\.(\w+)\s*=\s*{st_re}\.{re.escape(mret_field)}\s*\n\s*{st_re}\.(\w+)\s*=\s*{st_re}\.{re.escape(mret_count_field)}",
                ssrc,
            )
            if m_rz:
                ret_var, ret_count_var = m_rz.group(1), m_rz.group(2)
                break

    kdec_expr = kdec_cands.most_common(1)[0][0] if kdec_cands else ""
    tok_expr = tok_cands.most_common(1)[0][0] if tok_cands else ""
    kpool_expr = kpool_cands.most_common(1)[0][0] if kpool_cands else ""
    prng_expr = prng_cands.most_common(1)[0][0] if prng_cands else ""
    jmp_tbl_name = jmp_tbl_cands.most_common(1)[0][0] if jmp_tbl_cands else ""
    jmp_mod_var = jmp_mod_cands.most_common(1)[0][0] if jmp_mod_cands else ""

    if not jmp_tbl_name:
        for _, _, _, ssrc in all_sliced:
            if prng_expr and prng_expr in ssrc and "bxor" not in ssrc:
                m_jt = re.search(r"\b([A-Za-z_]\w*(?:\[\d+\])+)\[", ssrc)
                if m_jt and m_jt.group(1) != prng_expr and m_jt.group(1) != jmp_mod_var:
                    # Prefer the table indexed near `return`
                    m_ret_jt = re.search(r"(?:return\s+|local\s+\w+\s*=\s*)([A-Za-z_]\w*(?:\[\d+\])+)\[", ssrc)
                    if m_ret_jt:
                        jmp_tbl_name = m_ret_jt.group(1)
                        break

    globals_var = ""
    for _, _, hp, ssrc in all_sliced:
        if kdec_expr and kdec_expr in ssrc and "bxor((" in ssrc:
            st_re = re.escape(hp)
            mg = re.search(rf"^\s*([A-Za-z_]\w*(?:\[\d+\])+)\[{_br}\]\s*=\s*{st_re}\.", ssrc, re.M)
            if mg and _resolve_expr_in_env(mg.group(1), vm_env_map) is not None:
                globals_var = mg.group(1)
                break
    if not globals_var:
        for _, _, _, ssrc in all_sliced:
            if kdec_expr and kdec_expr in ssrc:
                mg = re.search(r"\band\s+\w+\(\)\s+or\s+([A-Za-z_]\w*(?:\[\d+\])+)\[", ssrc)
                if not mg:
                    mg = re.search(r"else\s*\n\s*[^\n]+=\s*([A-Za-z_]\w*(?:\[\d+\])+)\[", ssrc)
                if mg and _resolve_expr_in_env(mg.group(1), vm_env_map) is not None:
                    globals_var = mg.group(1)
                    break

    closure_fn_expr = ""
    for _, _, _, ssrc in all_sliced:
        mcl = re.search(r"=\s*([A-Za-z_]\w*(?:\[\d+\])+)\(\s*INSN\[2\]\s*,", ssrc)
        if mcl and mcl.group(1) not in (prng_expr, kdec_expr, tok_expr):
            closure_fn_expr = mcl.group(1)
            break
    if not closure_fn_expr:
        for _, _, _, ssrc in all_sliced:
            mcl = re.search(r"=\s*([A-Za-z_]\w*(?:\[\d+\])+)\(\s*\w+\s*,\s*\w+\s*\)", ssrc)
            if mcl and "for " in ssrc and mcl.group(1) not in (prng_expr, kdec_expr, tok_expr):
                closure_fn_expr = mcl.group(1)
                break

    loadk_src = ""
    for _, _, _, ssrc in all_sliced:
        if kdec_expr and kdec_expr in ssrc and (not globals_var or globals_var not in ssrc) and "bxor((" in ssrc and "INSN[4]" not in ssrc:
            loadk_src = ssrc
            break
    if not loadk_src:
        for _, _, _, ssrc in all_sliced:
            if kdec_expr and kdec_expr in ssrc and "bxor((" in ssrc:
                loadk_src = ssrc
                break

    tok_fn_obj = _resolve_expr_in_env(tok_expr, vm_env_map)
    track_tbl: LuaTable | None = None
    if type(tok_fn_obj) is LuaClosure:
        tok_src = _fmt_node(fold_const_arith(tok_fn_obj.func_body))
        tok_st_p = re.escape(tok_fn_obj.params[0])
        m_tr = re.search(rf"local\s+(\w+)\s*=\s*([A-Za-z_]\w*(?:\[\d+\])+)\[\s*{tok_st_p}\s*\]", tok_src)
        if m_tr:
            track_tbl = _resolve_expr_in_env(m_tr.group(2), vm_env_map)
            if not ki_field:
                m_tki = re.search(rf"\b{re.escape(m_tr.group(1))}\[5\]\s*~=\s*{tok_st_p}\.(\w+)", tok_src)
                if m_tki:
                    ki_field = m_tki.group(1)

    schema = VMFieldSchema(
        state_param=st_param,
        stack=stack_field,
        sp=sp_field,
        locals=locals_field,
        upvals=upvals_field,
        insn=insn_field,
        pc="",
        proto=proto_field,
        mret=mret_field,
        mret_count=mret_count_field,
        kblob="",
        pi=pi_field,
        kcache="",
        ret_var=ret_var,
        ret_count_var=ret_count_var,
        kdec_fn=kdec_expr,
        prng_fn=prng_expr,
        jmp_tbl=jmp_tbl_name,
        protos_tbl=protos_name,
        globals_var=globals_var,
        closure_fn=closure_fn_expr,
        token_fn=tok_expr,
        q_field=q_field,
        ki_field=ki_field,
        kwords_field=kwords_field,
        kpool_expr=kpool_expr,
        vararg_tbl=vararg_tbl,
        vararg_cnt=vararg_cnt,
        boot_upv=boot_upv_name,
    )

    jmp_mod_resolved = _resolve_expr_in_env(jmp_mod_var, vm_env_map)
    return {
        "is_v109": True,
        "boot_upv_name": boot_upv_name,
        "boot_upv_tbl": boot_upv_tbl,
        "vm_env_map": vm_env_map,
        "protos_tbl": protos_tbl,
        "dmap_tbl": dmap_tbl,
        "h_key": h_key,
        "d_key": d_key,
        "track_tbl": track_tbl,
        "schema": schema,
        "known_upvals": {boot_upv_name},
        "kdec_fn": _resolve_expr_in_env(kdec_expr, vm_env_map),
        "token_fn": tok_fn_obj,
        "prng_fn": _resolve_expr_in_env(prng_expr, vm_env_map),
        "dispatch_fn": exec_fn,
        "jmp_tbl": _resolve_expr_in_env(jmp_tbl_name, vm_env_map),
        "jmp_mod": int(jmp_mod_var) if jmp_mod_var.isdigit() else int(jmp_mod_resolved),
        "loadk_src": loadk_src,
        "exec_src": exec_src,
        "factory_upv_fn": _factory_upv_for,
    }


def extract_nerix_vm(chunk: Chunk, *, max_steps: int = 60_000_000) -> ExtractedNerixVM:
    """Execute the Nerix wrapper up to VM entry, unpack all protos, and decode all IR."""
    from deobfuscation.nerix.container import unwrap_container
    from core.ast.nodes import Block, CallExpr, CallStmt, DoStmt, IdentifierExpr, IfStmt, LocalStmt

    chunk = fold_const_arith(chunk)
    unwrapped = unwrap_container(chunk, _walk_ast)
    inner_source = None
    if unwrapped is not None:
        chunk, inner_source = unwrapped
        chunk = fold_const_arith(chunk)

    trap_conditions: list[Any] = []

    def neutralize_traps(ch: Chunk) -> None:
        # A terminal uninitialized-local call is an unconditional failure, not
        # user code. These clauses guard sandbox/environment integrity checks.
        for node in _walk_ast(ch):
            if not isinstance(node, IfStmt):
                continue
            for clause in node.clauses:
                statements = clause.body.statements
                if not statements or not isinstance(statements[-1], DoStmt):
                    continue
                tail = statements[-1].body.statements
                if (len(tail) == 2 and isinstance(tail[0], LocalStmt)
                        and len(tail[0].names) == 1 and not tail[0].values
                        and isinstance(tail[1], CallStmt) and isinstance(tail[1].call, CallExpr)
                        and isinstance(tail[1].call.callee, IdentifierExpr)
                        and tail[1].call.callee.name == tail[0].names[0].name
                        and not tail[1].call.args):
                    trap_conditions.append(clause.condition)
                    clause.body = Block(statements=[])

    neutralize_traps(chunk)
    layout_ref: list[dict[str, int]] = [_discover_proto_layout(chunk)]
    loaded_inner: dict[str, Any] = {"chunk": chunk if unwrapped else None, "source": inner_source}

    def on_load(inner_src: str, inner_ch: Chunk) -> None:
        folded_inner = fold_const_arith(inner_ch)
        inner_ch.body = folded_inner.body
        neutralize_traps(inner_ch)
        loaded_inner["chunk"] = inner_ch
        loaded_inner["source"] = inner_src
        layout_ref[0] = _discover_proto_layout(inner_ch)

    captured: dict[str, Any] = {}
    pending_step: dict[str, Any] = {}
    unpack_state: dict[str, Any] = {"pi": 0, "protos_tbl": None, "is_v109": False}
    v109_exec_cand: list[LuaClosure] = []

    def stop_hook(fn: LuaClosure, args: list[Any], _vm: MiniLua) -> bool:
        # Cheap gates first: this hook runs on every Lua closure call, so keep the
        # steady-state path free of layout/dict churn.
        cur_unpack_pi = unpack_state["pi"]
        if cur_unpack_pi:
            cur_layout = layout_ref[0]
            ds_idx = cur_layout["ds"]
            tail_end_idx = cur_layout["tail_end"]
            ptbl = unpack_state["protos_tbl"]
            cur_p = ptbl.rawget(cur_unpack_pi) if type(ptbl) is LuaTable else None
            if unpack_state["is_v109"]:
                cs_idx_u = cur_layout["cs"]
                ps_idx_u = cur_layout["ps"]
                p7_idx_u = cur_layout["p7"]
                return (
                    type(cur_p) is LuaTable
                    and cur_p.rawget(cs_idx_u) is not None
                    and type(cur_p.rawget(ps_idx_u)) is LuaTable
                    and type(cur_p.rawget(p7_idx_u)) is LuaTable
                    and type(cur_p.rawget(ds_idx)) in (LuaTable, LuaBuffer)
                )
            if (
                type(cur_p) is LuaTable
                and cur_p.rawget(tail_end_idx) == 0
                and type(cur_p.rawget(ds_idx)) in (LuaTable, LuaBuffer)
            ):
                return True

        # Second stage: once `step_fn` passes integrity gates and invokes the 2-arg handler `h(st, arg)`,
        # all step-entry flags (like V1.0.5 `Z[12] = 1`) are cleanly updated.
        if pending_step and len(args) == 2 and args[0] is pending_step["state"]:
            captured["step_fn"] = pending_step["step_fn"]
            captured["state"] = pending_step["state"]
            captured["st_param"] = pending_step["st_param"]
            captured["vm_env"] = pending_step["vm_env"]
            return True

        nparams = len(fn.params)
        # V1.0.9 capture: 4-param exec_fn(pi, st, v, d) followed by 3-arg handler(st, ki, insn_tbl)
        if nparams == 4 and len(args) == 4 and type(args[0]) is int and type(args[1]) is LuaTable and type(args[2]) is int:
            if not v109_exec_cand:
                v109_exec_cand.append(fn)
        if (
            nparams == 3
            and len(args) == 3
            and v109_exec_cand
            and type(args[0]) is LuaTable
            and type(args[1]) is int
            and type(args[2]) is LuaTable
        ):
            st3 = args[0]
            cur_layout = layout_ref[0]
            ps_idx = cur_layout["ps"]
            ds_idx = cur_layout["ds"]
            tail_end_idx = cur_layout["tail_end"]
            proto_tbl3 = None
            for _k, v in st3.map.items():
                if (
                    type(v) is LuaTable
                    and type(v.rawget(ps_idx)) is LuaTable
                    and type(v.rawget(ds_idx)) in (LuaTable, LuaBuffer)
                ):
                    proto_tbl3 = v
                    break
            if proto_tbl3 is not None:
                te3 = proto_tbl3.rawget(tail_end_idx)
                ps3 = proto_tbl3.rawget(ps_idx)
                if te3 == 0 or (type(te3) is int and type(ps3) is LuaTable and ps3.rawget(te3 + 1) is not None):
                    captured["is_v109"] = True
                    captured["exec_fn"] = v109_exec_cand[0]
                    captured["state"] = st3
                    captured["st_param"] = fn.params[0]
                    captured["vm_env"] = v109_exec_cand[0].env[-1] if v109_exec_cand[0].env else {}
                    return True

        if nparams not in (4, 5) or len(args) != nparams:
            return False

        cur_layout = layout_ref[0]
        ps_idx = cur_layout["ps"]
        ds_idx = cur_layout["ds"]
        tail_end_idx = cur_layout["tail_end"]

        # Candidate state table argument: index 3 in 5-arg step trampoline, index 2 in 4-arg __call trampoline
        st = None
        st_idx = -1
        for idx in ((3, 2) if nparams == 5 else (2, 1, 3)):
            if idx < len(args) and type(args[idx]) is LuaTable:
                cand = args[idx]
                for _k, v in cand.map.items():
                    if (
                        type(v) is LuaTable
                        and type(v.rawget(ps_idx)) is LuaTable
                        and type(v.rawget(ds_idx)) in (LuaTable, LuaBuffer)
                    ):
                        st = cand
                        st_idx = idx
                        break
                if st is not None:
                    break
        if st is None:
            return False

        # Find current instruction descriptor `P` and decoded instruction `ki`
        proto_tbl = None
        ki = None
        for _k, v in st.map.items():
            if (
                type(v) is LuaTable
                and type(v.rawget(ps_idx)) is LuaTable
                and type(v.rawget(ds_idx)) in (LuaTable, LuaBuffer)
            ):
                proto_tbl = v
            elif type(v) is LuaTable and v.rawlen() == 5 and type(v.rawget(5)) is int:
                ki = v.rawget(5)
        if ki is None:
            ki = args[4] if (nparams == 5 and type(args[4]) is int) else (
                args[1] if (nparams == 4 and type(args[1]) is int) else None
            )
        if proto_tbl is None or type(ki) is not int:
            return False

        tail_end = proto_tbl.rawget(tail_end_idx)
        if tail_end == 0 or (type(tail_end) is int and ki > tail_end):
            pending_step["step_fn"] = fn
            pending_step["state"] = st
            pending_step["st_param"] = fn.params[st_idx]
            pending_step["vm_env"] = fn.env[-1]
        return False

    vm = MiniLua(max_steps=max_steps, stop_hook=stop_hook, on_load=on_load)
    try:
        vm.run_chunk(chunk)
    except MiniLuaStop:
        pass

    if "vm_env" not in captured and not captured.get("is_v109"):
        raise RuntimeError("MiniLua did not reach Nerix VM dispatch entry")

    proto_layout = layout_ref[0]
    ps_idx = proto_layout["ps"]
    cs_idx = proto_layout["cs"]
    dk_idx = proto_layout["dk"]
    ds_idx = proto_layout["ds"]
    tail_end_idx = proto_layout["tail_end"]
    nparams_idx = proto_layout["nparams"]
    vararg_idx = proto_layout["is_vararg"]

    state = captured["state"]
    st_param = captured["st_param"]
    is_v109 = bool(captured.get("is_v109"))

    if is_v109:
        info = _discover_v109_objects(vm, captured["exec_fn"], state, proto_layout, st_param)
        vm_env = info["vm_env_map"]
        extra_envs: list[dict[str, Any]] = []
    else:
        vm_env = captured["vm_env"]
        step_fn = captured["step_fn"]
        info = _discover_vm_objects(vm, vm_env, state, step_fn, proto_layout, st_param)
        extra_envs = info["extra_envs"]

    schema: VMFieldSchema = info["schema"]
    dispatch_map_tbl: LuaTable = info["dispatch_map_tbl"] if not is_v109 else info["dmap_tbl"]
    protos_tbl: LuaTable = info["protos_tbl"]
    dispatch_fn = info["dispatch_fn"]
    kdec_fn = info["kdec_fn"]
    token_fn = info.get("token_fn")
    prng_fn = info["prng_fn"]
    jmp_tbl: LuaTable = info["jmp_tbl"]
    jmp_mod: int = int(info["jmp_mod"])

    n_protos = protos_tbl.rawlen()
    if type(dispatch_fn) is LuaClosure:
        unpack_state["protos_tbl"] = protos_tbl
        unpack_state["is_v109"] = is_v109
        for pi in range(2, n_protos + 1):
            unpack_state["pi"] = pi
            pending_step.clear()
            try:
                vm.call(dispatch_fn, [pi, LuaTable(), 0, None])
            except MiniLuaStop:
                pass
        unpack_state["pi"] = 0
    vm.stop_hook = None

    dispatch_src = (
        _fmt_node(fold_const_arith(dispatch_fn.func_body))
        if type(dispatch_fn) is LuaClosure
        else info["step_src"]
    )
    m_blk = re.search(r"//?\s*(\d+)\s*[\)\s]*\+\s*1", dispatch_src)
    dk_block = int(m_blk.group(1)) if m_blk else proto_layout["dk_block"]

    handlers: dict[int, HandlerSpec] = {}
    handler_by_id: dict[Any, int] = {}
    known_upvals: set[str] = info["known_upvals"]
    if not is_v109:
        handlers_tbl: LuaTable = info["handlers_tbl"]
        for hid in range(1, handlers_tbl.rawlen() + 1):
            h = handlers_tbl.rawget(hid)
            handler_by_id[id(h)] = hid
            if type(h) is LuaClosure:
                handlers[hid] = classify_handler(hid, h.func_body, schema, known_upvals=known_upvals)

    loadk_src = info["loadk_src"]
    m_k = re.search(
        r"bxor\(\(([^-\n]+)-\s*([A-Za-z_]\w*(?:\[\d+\])*)\[(\d+)\]\)\s*\*\s*\2\[(\d+)\]\s*%\s*([A-Za-z_0-9]+(?:\[\d+\])*),\s*"
        r"[A-Za-z_]\w*(?:\[\d+\])*\((\d+),\s*([^\n]+?)\)\s*%\s*([A-Za-z_0-9]+(?:\[\d+\])*)\)",
        loadk_src,
    )
    if m_k:
        lli_name = m_k.group(2)
        lli_sub_idx = int(m_k.group(3))
        lli_mul_idx = int(m_k.group(4))
        k_mod1_raw = m_k.group(5)
        k_prng_seed = int(m_k.group(6))
        prng_arg2_expr = m_k.group(7).strip()
        k_mod2_raw = m_k.group(8)
    else:
        m_kc = re.search(
            r"bxor\([A-Za-z_]\w*(?:\[\d+\])*\((\d+),\s*([^\n]+?)\)\s*%\s*([A-Za-z_0-9]+(?:\[\d+\])*),\s*"
            r"\(([^-\n]+)-\s*([A-Za-z_]\w*(?:\[\d+\])*)\[(\d+)\]\)\s*\*\s*\5\[(\d+)\]\s*%\s*([A-Za-z_0-9]+(?:\[\d+\])*)\)",
            loadk_src,
        )
        if not m_kc:
            raise RuntimeError(f"Could not extract constant-index formula from LOADK AST:\n{loadk_src}")
        k_prng_seed = int(m_kc.group(1))
        prng_arg2_expr = m_kc.group(2).strip()
        k_mod2_raw = m_kc.group(3)
        lli_name = m_kc.group(5)
        lli_sub_idx = int(m_kc.group(6))
        lli_mul_idx = int(m_kc.group(7))
        k_mod1_raw = m_kc.group(8)

    lli_tbl = _resolve_expr_in_env(lli_name, vm_env, extra_envs)
    k_sub = int(lli_tbl.rawget(lli_sub_idx))
    k_mul = int(lli_tbl.rawget(lli_mul_idx))
    k_mod1 = int(k_mod1_raw) if k_mod1_raw.isdigit() else int(_resolve_expr_in_env(k_mod1_raw, vm_env, extra_envs))
    k_mod2 = int(k_mod2_raw) if k_mod2_raw.isdigit() else int(_resolve_expr_in_env(k_mod2_raw, vm_env, extra_envs))

    # Formula A: `op % op_mod + ki * ki_mul`
    # Formula B: `<st>.<q_field> + <perm_tbl>[<ki_var>]` (or `<perm_tbl>[<ki_var>] + <st>.<q_field>`)
    m_ka = re.search(r"%\s*(\d+)\s*\+\s*\w+\s*\*\s*(\d+)", prng_arg2_expr)
    k_perm_tbl: LuaTable | None = None
    k_op_mod = 176
    k_ki_mul = 2
    if m_ka:
        k_op_mod = int(m_ka.group(1))
        k_ki_mul = int(m_ka.group(2))
    else:
        m_kb = re.search(
            r"(?:[A-Za-z_]\w*\.\w+\s*\+\s*([A-Za-z_]\w*(?:\[\d+\])*)\[\w+\]|([A-Za-z_]\w*(?:\[\d+\])*)\[\w+\]\s*\+\s*[A-Za-z_]\w*\.\w+)",
            prng_arg2_expr,
        )
        if not m_kb:
            raise RuntimeError(f"Unsupported LOADK PRNG key expression in AST: {prng_arg2_expr!r}\n{loadk_src}")
        ptbl_name = m_kb.group(1) or m_kb.group(2)
        k_perm_tbl = _resolve_expr_in_env(ptbl_name, vm_env, extra_envs)

    j_prng_seed = None
    if is_v109:
        for _, _, _, ssrc in []:
            pass
        mj_seed = None
        # Find jump seed from sample JMP handler or dispatch
        hmap1 = dispatch_map_tbl.rawget(1)
        for op_probe in range(256):
            try:
                ent = vm.get_tbl(hmap1, op_probe + 1)
            except Exception:
                ent = None
            if type(ent) is not LuaTable:
                if op_probe >= 192:
                    break
                continue
            hf = ent.rawget(info["h_key"])
            dt = ent.rawget(info["d_key"])
            if type(hf) is LuaClosure and type(dt) is LuaTable:
                d_tup = tuple(int(dt.rawget(i)) for i in range(1, 6))
                f_upv = info["factory_upv_fn"](hf)
                sp_tmp = classify_handler(
                    op_probe + 1,
                    hf.func_body,
                    schema,
                    known_upvals={info["boot_upv_name"], f_upv},
                    slot_perm=d_tup,
                    factory_upv=f_upv,
                )
                if sp_tmp.jump_slot is not None:
                    mj_seed = re.search(r"PRNG\((\d+),", sp_tmp.canonical_src)
                    if mj_seed:
                        j_prng_seed = int(mj_seed.group(1))
                        break
    else:
        for spec in handlers.values():
            if spec.jump_slot is not None:
                mj_seed = re.search(r"PRNG\((\d+),", spec.canonical_src)
                if mj_seed:
                    j_prng_seed = int(mj_seed.group(1))
                    break
    if j_prng_seed is None:
        raise RuntimeError("Could not extract jump PRNG seed from jump handlers")

    track_tbl: LuaTable | None = info.get("track_tbl")
    track_rec: LuaTable | None = track_tbl.rawget(state) if type(track_tbl) is LuaTable else None
    deferred_constants: list[tuple[Any, ...]] = []

    def decode_const(raw_k: int, op: int, ki: int, q: int, kstate: LuaTable, pi_val: int, p_tbl: LuaTable) -> Any:
        if k_perm_tbl is not None:
            prng_key = q + int(k_perm_tbl.rawget(ki) or 0)
        else:
            prng_key = (op % k_op_mod) + ki * k_ki_mul
        idx = (((raw_k - k_sub) * k_mul) % k_mod1) ^ (
            vm.call(prng_fn, [k_prng_seed, prng_key]) % k_mod2
        )
        if is_v109 and type(token_fn) is LuaClosure:
            kstate.rawset(schema.pi, pi_val)
            kstate.rawset(schema.proto, p_tbl)
            if schema.kwords_field:
                kstate.rawset(schema.kwords_field, p_tbl.rawget(cs_idx))
            if schema.ki_field:
                kstate.rawset(schema.ki_field, ki)
            if type(track_rec) is LuaTable:
                track_rec.rawset(1, True)
                track_rec.rawset(2, pi_val)
                track_rec.rawset(3, p_tbl)
                track_rec.rawset(4, None)
                track_rec.rawset(5, ki)
            tok = vm.call(token_fn, [kstate, idx])
            try:
                return vm.call(kdec_fn, [idx, kstate, tok])
            except Exception as exc:
                deferred_constants.append((raw_k, op, ki, q, kstate, pi_val, p_tbl, exc))
                return None
        return vm.call(kdec_fn, [idx, kstate])

    def decode_jump(raw_j: int, ki: int) -> int:
        return int(jmp_tbl.rawget((raw_j - vm.call(prng_fn, [j_prng_seed, ki])) % jmp_mod))

    next_v109_hid = 1
    decoded_protos: list[DecodedProto] = []
    for pi in range(1, n_protos + 1):
        P = protos_tbl.rawget(pi)
        nparams = int(P.rawget(nparams_idx) or 0)
        ps: LuaTable = P.rawget(ps_idx)
        cs: LuaTable = P.rawget(cs_idx)
        dk: LuaTable = P.rawget(dk_idx)
        ds: LuaTable | LuaBuffer = P.rawget(ds_idx)
        is_vararg = bool(P.rawget(vararg_idx))
        hmap: LuaTable = dispatch_map_tbl.rawget(pi)

        if is_v109:
            state.rawset(schema.pi, pi)
            state.rawset(schema.proto, P)
            if schema.kwords_field:
                state.rawset(schema.kwords_field, cs)
            kstate = state
        else:
            kstate = LuaTable()
            kstate.rawset(schema.kblob, cs)
            kstate.rawset(schema.pi, pi)
            kstate.rawset(schema.kcache, LuaTable())

        insns: list[DecodedInsn] = []
        ninsns = ps.rawlen()
        for ki in range(1, ninsns + 1):
            q = int(ps.rawget(ki))
            key = int(dk.rawget((ki - 1) // dk_block + 1))
            w = _read_ds_word(ds, q) ^ key
            op = w & 255
            a = (w >> 8) & 255
            b = (w >> 16) & 255
            c = (w >> 24) & 255
            off = 1
            if a == 255:
                a = _read_ds_word(ds, q + off) ^ key
                off += 1
            if b == 255:
                b = _read_ds_word(ds, q + off) ^ key
                off += 1
            if c == 255:
                c = _read_ds_word(ds, q + off) ^ key
                off += 1

            if is_v109:
                entry = vm.get_tbl(hmap, op + 1) or vm.get_tbl(hmap, 1)
                h_fn = entry.rawget(info["h_key"])
                d_tbl = entry.rawget(info["d_key"])
                d_tup = tuple(int(d_tbl.rawget(i)) for i in range(1, 6))
                hkey = (id(h_fn), d_tup)
                hid = handler_by_id.get(hkey)
                if hid is None:
                    hid = next_v109_hid
                    next_v109_hid += 1
                    handler_by_id[hkey] = hid
                    f_upv = info["factory_upv_fn"](h_fn)
                    handlers[hid] = classify_handler(
                        hid,
                        h_fn.func_body,
                        schema,
                        known_upvals={info["boot_upv_name"], f_upv},
                        slot_perm=d_tup,
                        factory_upv=f_upv,
                    )
                spec = handlers[hid]
            else:
                h_fn = vm.get_tbl(hmap, op + 1) or vm.get_tbl(hmap, 1)
                hid = handler_by_id[id(h_fn)]
                spec = handlers[hid]

            extra_slots: dict[int, int] = {}
            if spec.bitpack_fields:
                word_cache: dict[tuple[int, int, int, int], int] = {}
                for bf in spec.bitpack_fields:
                    wkey = (bf.insn_slot, bf.mul, bf.add, bf.xor_mod)
                    wval = word_cache.get(wkey)
                    if wval is None:
                        raw_slot = (0, op, a, b, c, ki)[bf.insn_slot]
                        wval = raw_slot ^ ((pi * bf.mul + bf.add) % bf.xor_mod)
                        word_cache[wkey] = wval
                    extra_slots[bf.slot] = (wval // bf.divisor) % bf.mod

            has_const = False
            const_val = None
            if spec.k_slot is not None:
                raw_k = (0, op, a, b, c)[spec.k_slot]
                const_val = decode_const(raw_k, op, ki, q, kstate, pi, P)
                has_const = True

            j1 = None
            j2 = None
            if spec.jump_slot is not None:
                raw_j1 = (0, op, a, b, c)[spec.jump_slot]
                j1 = decode_jump(raw_j1, ki)
            if spec.alt_jump_slot is not None:
                raw_j2 = (0, op, a, b, c)[spec.alt_jump_slot]
                j2 = decode_jump(raw_j2, ki)

            insns.append(
                DecodedInsn(
                    ki=ki,
                    hid=hid,
                    spec=spec,
                    op=op,
                    a=a,
                    b=b,
                    c=c,
                    const_val=const_val,
                    has_const=has_const,
                    jump_target=j1,
                    alt_jump_target=j2,
                    extra_slots=extra_slots,
                )
            )

        decoded_protos.append(
            DecodedProto(
                pi=pi,
                nparams=nparams,
                is_vararg=is_vararg,
                insns=insns,
            )
        )

    result = ExtractedNerixVM(
        protos=decoded_protos,
        handlers=handlers,
        schema=schema,
        inner_chunk=loaded_inner["chunk"],
        inner_source=loaded_inner["source"],
    )
    if deferred_constants:
        from deobfuscation.nerix.sealed import unlock_constants

        unlock_constants(result, vm, kdec_fn, trap_conditions)
        pending = list(deferred_constants)
        deferred_constants.clear()
        for raw_k, op, ki, q, kstate, pi_val, p_tbl, original_error in pending:
            insn = decoded_protos[pi_val - 1].insns[ki - 1]
            insn.const_val = decode_const(raw_k, op, ki, q, kstate, pi_val, p_tbl)
        if deferred_constants:
            raise RuntimeError("Nerix sealed constants remain locked") from deferred_constants[0][-1]
    return result
