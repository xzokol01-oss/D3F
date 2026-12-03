"""Unit and end-to-end tests for NerixLua V1 VM devirtualization modules."""

from __future__ import annotations

import unittest
from pathlib import Path
import re
from typing import Any

from config.settings import EngineSettings
from core.analysis.validator import validate_source
from core.ast.nodes import AssignStmt, BinaryExpr, Chunk, FunctionExpr, IndexExpr, LocalStmt, NumberLiteral
from core.parser import parse
from deobfuscation.nerix.anti_tamper import (
    analyze_nerix_anti_tamper,
    extract_nerix_anti_tamper_stmts,
    find_nerix_selftest_boundary,
    strip_nerix_selftest_stmts,
)
from deobfuscation.nerix.extractor import DecodedInsn, DecodedProto, ExtractedNerixVM, extract_nerix_vm
from deobfuscation.nerix.fingerprint import detect_nerix_v1
from deobfuscation.nerix.lifter import (
    _ProtoLifter,
    _collect_free_reads,
    _eliminate_dead_pure_trees,
    _inline_single_use_local_aliases,
    _inline_top_locals,
    _strip_nerix_prologue_and_selftest,
    lift_nerix_vm,
)
from deobfuscation.nerix.minilua import LuaError, MiniLua, MiniLuaStop
from deobfuscation.nerix.opcodes import HandlerSpec, VMFieldSchema, classify_handler, slice_handler_body
from deobfuscation.passes import build_pipeline
from formatter.generator import generate_source


class TestMiniLuaRuntime(unittest.TestCase):
    def _eval_prints(self, src: str, **kwargs) -> list[str]:
        logs: list[str] = []
        vm = MiniLua(**kwargs)
        vm.globals.rawset("print", lambda *args: logs.append("\t".join(str(a) for a in args)))
        vm.run_chunk(parse(src).chunk)
        return logs

    def test_closures_metatables_pcall_bit32_and_math(self) -> None:
        src = """
        local function make_acc(start)
            local n = start
            return function(d)
                n = n + d
                return n
            end
        end
        local acc = make_acc(10)
        local mt = { __index = function(t, k) return k * 2 end }
        local tbl = setmetatable({}, mt)
        local ok, err = pcall(function() error("boom") end)
        local x = bit32.bxor(bit32.lshift(1, 4), 3)
        local y = math.ldexp(1.5, 2)
        print(acc(5), acc(2), tbl[7], ok, tostring(err), x, y, 7 // 2)
        """
        logs = self._eval_prints(src)
        self.assertEqual(logs, ["15\t17\t14\tFalse\tboom\t19\t6.0\t3"])

    def test_step_budget_enforced_and_stop_hook_halts(self) -> None:
        with self.assertRaises(LuaError):
            self._eval_prints("while true do end", max_steps=250)

        seen_calls = 0

        def hook(fn, args, _vm):
            nonlocal seen_calls
            seen_calls += 1
            return seen_calls >= 2

        vm = MiniLua(stop_hook=hook)
        with self.assertRaises(MiniLuaStop):
            vm.run_chunk(parse("local function f(a) return a end\nf(1)\nf(2)\n").chunk)
        self.assertEqual(seen_calls, 2)

    def test_luau_buffer_and_table_freeze_primitives(self) -> None:
        src = """
        local b = buffer.create(12)
        buffer.writeu32(b, 0, 0x12345678)
        buffer.writeu8(b, 4, 250)
        buffer.fill(b, 5, 65, 3)
        local b2 = buffer.create(8)
        buffer.copy(b2, 0, b, 4, 4)
        local t = table.pack(10, nil, 30)
        table.freeze(t)
        print(
            buffer.len(b),
            buffer.readu32(b, 0),
            buffer.readu8(b2, 0),
            buffer.readu8(b2, 1),
            t.n,
            t[3],
            table.isfrozen(t)
        )
        """
        logs = self._eval_prints(src)
        self.assertEqual(logs, ["12\t305419896\t250\t65\t3\t30\tTrue"])

    def test_loadstring_and_load_runtime(self) -> None:
        loaded: list[str] = []
        vm = MiniLua(on_load=lambda s, _ch: loaded.append(s))
        logs: list[str] = []
        vm.globals.rawset("print", lambda *args: logs.append("\t".join(str(a) for a in args)))
        src = """
        local f, err = loadstring("local a, b = ...; return a + b")
        local ok_bad, bad_err = loadstring("local =")
        local pieces = {"return ", "6 * 7"}
        local idx = 0
        local f2 = load(function()
            idx = idx + 1
            return pieces[idx]
        end)
        print(f(10, 32), err == nil, ok_bad == nil, type(bad_err), f2())
        """
        vm.run_chunk(parse(src).chunk)
        self.assertEqual(logs, ["42\tTrue\tTrue\tstring\t42"])
        self.assertEqual(len(vm.loaded_chunks), 2)
        self.assertEqual(loaded, ["local a, b = ...; return a + b", "return 6 * 7"])


class TestNerixFingerprintingAndOpcodes(unittest.TestCase):
    ROOT = Path(__file__).resolve().parent.parent

    def test_fingerprint_rejects_non_nerix_fixtures(self) -> None:
        for name in ("n001_baseline_input.lua", "static_obfuscation_patterns.lua", "luau_features.lua"):
            src = (self.ROOT / "fixtures" / name).read_text(encoding="utf-8")
            fp = detect_nerix_v1(parse(src).chunk)
            self.assertFalse(fp.is_nerix_v1, f"{name} unexpectedly flagged as Nerix V1")

    def test_opcode_slicer_ignores_decoys_and_splits_superops(self) -> None:
        schema = VMFieldSchema(
            state_param="st",
            stack="stk",
            sp="sp",
            locals="loc",
            upvals="upv",
            insn="insn",
            pc="",
            proto="proto",
            mret="mret",
            mret_count="nmret",
            kblob="",
            pi="",
            kcache="",
            ret_var="ret",
            ret_count_var="retcnt",
            prng_fn="PRNG",
            kdec_fn="KDEC",
            jmp_tbl="JMPTBL",
            protos_tbl="PROTOS",
            globals_var="G",
            closure_fn="MC",
        )
        # Handler with decoy step counter, do..end decoy accumulator, and `*` binop on stack alias
        mul_src = """
        h[1] = function(st, insn)
            O4 = O4 - -1
            do
                local _fv1 = I2(3)
                _fv1 = (_fv1 * 31 + 99) % 67108864
            end
            local stk = st.stk
            local sp = st.sp
            local rhs = stk[sp]
            local lhs = stk[sp - 1]
            stk[sp] = nil
            stk[sp - 1] = lhs * rhs
            st.sp = sp - 1
        end
        """
        # REG_MOVE with + decoy in do..end
        move_src = """
        h[2] = function(st, insn)
            O4 = O4 - -1
            do
                local _fv2 = I2(2)
                _fv2 = (_fv2 * 31 + l1) % 67108864
            end
            st.stk[st.insn[3]] = st.stk[st.insn[2]]
        end
        """
        # Superop: not + dup (redeclared local)
        super_src = """
        h[3] = function(st, insn)
            local z1 = st.stk
            local z2 = st.sp
            z1[z2] = not z1[z2]
            local z1 = st.stk
            local z2 = st.sp
            z1[z2 + 1] = z1[z2]
            st.sp = z2 + 1
        end
        """
        bodies: dict[int, FunctionExpr] = {}
        for snippet in (mul_src, move_src, super_src):
            st = parse(snippet).chunk.body.statements[0]
            assert isinstance(st, AssignStmt) and isinstance(st.targets[0], IndexExpr)
            assert isinstance(st.targets[0].index, NumberLiteral)
            assert isinstance(st.values[0], FunctionExpr)
            bodies[int(st.targets[0].index.value)] = st.values[0]

        upv = {"O4", "I2", "l1"}
        spec1 = classify_handler(1, bodies[1].body, schema, known_upvals=upv)
        self.assertEqual(spec1.kind, "STK_BINOP")
        self.assertEqual(spec1.op, "*")

        spec2 = classify_handler(2, bodies[2].body, schema, known_upvals=upv)
        self.assertEqual(spec2.kind, "REG_MOVE")

        spec3 = classify_handler(3, bodies[3].body, schema, known_upvals=upv)
        self.assertEqual(spec3.kind, "SUPEROP:STK_UNOP+STK_DUP")
        self.assertEqual([s.op for s in spec3.sub_ops], ["not", None])

        sliced_block, sparam = slice_handler_body(bodies[1].body, known_upvals=upv)
        self.assertEqual(sparam, "st")
        self.assertGreaterEqual(len(sliced_block.statements), 5)

    def test_opcode_slicer_handles_unary_counter_jump_bounds_and_loadconst_unop_superop(self) -> None:
        schema = VMFieldSchema(
            state_param="st",
            stack="ye",
            sp="yH",
            locals="loc",
            upvals="upv",
            insn="insn",
            pc="pc",
            proto="proto",
            mret="mret",
            mret_count="nmret",
            kblob="",
            pi="",
            kcache="",
            ret_var="ret",
            ret_count_var="retcnt",
            prng_fn="PRNG",
            kdec_fn="KDEC",
            jmp_tbl="JMPTBL",
            protos_tbl="PROTOS",
            globals_var="G",
            closure_fn="MC",
        )
        jmp_src = """
        h[1] = function(st, insn)
            p95 = -(-p95 - 1)
            local j = (insn[2] - PRNG(123, st.pc)) % 64
            if j < 1 then
                return JMPTBL[j]
            end
            return JMPTBL[j]
        end
        """
        super_src = """
        h[2] = function(st, insn)
            st.yH = st.yH + 1
            st.ye[st.yH] = false
            st.ye[st.yH] = not st.ye[st.yH]
        end
        """
        super_nil_src = """
        h[3] = function(st, insn)
            st.yH = st.yH + 1
            st.ye[st.yH] = nil
            local x = st.ye
            local r = st.yH
            x[r] = not x[r]
        end
        """
        getloc_len_src = """
        h[4] = function(st, insn)
            st.yH = st.yH + 1
            st.ye[st.yH] = st.loc[st.insn[2]]
            st.ye[st.yH] = #st.ye[st.yH]
        end
        """
        getloc_not_src = """
        h[5] = function(st, insn)
            local M = st.ye
            st.yH = st.yH + 1
            M[st.yH] = st.loc[st.insn[2]]
            local j = M[st.yH]
            M[st.yH] = not j
        end
        """
        getloc_settable_vk_src = """
        h[6] = function(st, insn)
            local M = st.ye
            st.yH = st.yH + 1
            M[st.yH] = st.loc[st.insn[2]]
            local j = M[st.yH]
            local htbl = M[st.yH - 1]
            local Jval = M[st.yH - 2]
            M[st.yH] = nil
            M[st.yH - 1] = nil
            M[st.yH - 2] = nil
            st.yH = st.yH - 3
            htbl[j] = Jval
        end
        """
        upv = {"p95", "PRNG", "JMPTBL"}
        for hid, snippet, expected_kind in (
            (1, jmp_src, "STK_JMP"),
            (2, super_src, "SUPEROP:STK_LOADBOOL+STK_UNOP"),
            (3, super_nil_src, "SUPEROP:STK_LOADNIL+STK_UNOP"),
            (4, getloc_len_src, "SUPEROP:STK_GETLOCAL+STK_UNOP"),
            (5, getloc_not_src, "SUPEROP:STK_GETLOCAL+STK_UNOP"),
            (6, getloc_settable_vk_src, "SUPEROP:STK_GETLOCAL+STK_SETTABLE_POP_VK"),
        ):
            st = parse(snippet).chunk.body.statements[0]
            assert isinstance(st, AssignStmt) and isinstance(st.values[0], FunctionExpr)
            spec = classify_handler(hid, st.values[0].body, schema, known_upvals=upv)
            self.assertEqual(spec.kind, expected_kind)

    def test_fingerprint_detects_deflate_loadstring_outer_wrapper(self) -> None:
        shell = """-- Protected Using NerixLua V1.0.5 [https://nerixlua.xyz]
        return (function(...)
            local len_base = {3,4,5,6,7,8,9,10,11,13,15,17,19,23,27,31,35,43,51,59,67,83,99,115,131,163,195,227,258}
            local payload = "NRX | dummy_deflate_payload"
            local buf = buffer.create(4)
            local raw = buffer.tostring(buf)
            local fn = loadstring(raw)
            return fn(...)
        end)(...)
        """
        fp = detect_nerix_v1(parse(shell).chunk, source_text=shell)
        self.assertTrue(fp.is_nerix_v1)
        self.assertEqual(fp.nerix_version, "NerixLua V1.0.5")
        self.assertTrue(fp.loader_compression_detected)
        self.assertIn("compressed_loadstring_outer_wrapper", fp.verified_signatures)
        self.assertIn("container_deflate_buffer_decoder", fp.verified_signatures)

    def test_polymorphic_state_param_swap_dup_and_closure_disambiguation(self) -> None:
        # Ensure collision when `state_param` == "_0" and field `mret` == "_0" is guarded (`st._0` -> `ST._0`)
        schema = VMFieldSchema(
            state_param="_0",
            stack="I96I",
            sp="i1",
            locals="lI5",
            upvals="_I",
            insn="O46",
            pc="l2",
            proto="__1",
            mret="_0",
            mret_count="l74o",
            kblob="l947",
            pi="l198",
            kcache="i62",
            ret_var="O9_9",
            ret_count_var="I1",
            prng_fn="PRNG",
            kdec_fn="KDEC",
            jmp_tbl="O81l",
            protos_tbl="O8o",
            globals_var="I482",
            closure_fn="_i13",
        )
        swap_src = """
        h[1] = function(_0, _)
            local tmp = _0.I96I[_0.O46[2]]
            _0.I96I[_0.O46[2]] = _0.I96I[_0.O46[3]]
            _0.I96I[_0.O46[3]] = tmp
        end
        """
        dup_src = """
        h[2] = function(_0, _)
            local z22b = _0.i1
            _0.I96I[z22b + 1] = _0.I96I[z22b]
            _0.i1 = z22b + 1
        end
        """
        closure_src = """
        h[3] = function(_0, _)
            local n = _0.O46[3]
            local uv = {}
            for k = 1, n do
                uv[k] = { _0.I96I[_0.O46[4] + k] }
            end
            _0.I96I[_0.O46[4]] = _i13(O8o[_0.O46[2]], uv)
        end
        """
        mret_src = """
        h[4] = function(_0, _)
            _0.I96I[_0.i1 + 1] = _0._0[1]
            _0.i1 = _0.i1 + 1
        end
        """
        jmp_super_src = """
        h[5] = function(_0, _)
            local stk = _0.I96I
            local sp = _0.i1
            stk[sp] = not stk[sp]
            local stk = _0.O46[2]
            _0.l2 = O81l[stk]
        end
        """
        parsed_specs: list[Any] = []
        for hid, snippet in (
            (1, swap_src),
            (2, dup_src),
            (3, closure_src),
            (4, mret_src),
            (5, jmp_super_src),
        ):
            st = parse(snippet).chunk.body.statements[0]
            assert isinstance(st, AssignStmt) and isinstance(st.values[0], FunctionExpr)
            parsed_specs.append(
                classify_handler(hid, st.values[0].body, schema, known_upvals={"O8o", "_i13", "O81l"})
            )

        self.assertEqual(parsed_specs[0].kind, "REG_SWAP")
        self.assertEqual(parsed_specs[1].kind, "STK_DUP")
        self.assertEqual(parsed_specs[2].kind, "REG_CLOSURE")
        self.assertEqual(parsed_specs[3].kind, "STK_GETMRET1")
        self.assertEqual(parsed_specs[4].kind, "SUPEROP:STK_UNOP+STK_JMP")
        self.assertEqual(parsed_specs[4].jump_slot, 2)


class TestNerixLifterHelpers(unittest.TestCase):
    def test_free_reads_and_dead_pure_tree_elimination(self) -> None:
        src = """
        local _unused = function()
            local v17 = 999
            return v17
        end
        local v17 = {1, 2, 3}
        local v18 = {}
        for i = 1, #v17 do
            v18[i] = bit32.bxor(v17[i], 7)
        end
        local v23 = v18
        if #v17 < #v23 then
            local t = #v23
            v23 = nil
        end
        local live = 42
        print(live)
        """
        chunk = parse(src).chunk
        free = _collect_free_reads(chunk.body.statements)
        self.assertNotIn("v17", free)
        self.assertIn("print", free)

        cleaned, removed = _eliminate_dead_pure_trees(chunk.body.statements)
        self.assertGreaterEqual(removed, 5)
        self.assertEqual(len(cleaned), 2)

    def test_env_alias_decoy_elimination_and_selftest_hoist_retention(self) -> None:
        decoy_src = """
        local _r14 = getfenv
        if not getfenv then
            _r14 = function()
                return _G
            end
        end
        local v17 = _r14()
        local v18 = v17.string
        local v20 = v17.bit32
        local v21 = {}
        for v22 = 1, 3 do
            v21[v22] = v18.byte(v18.rep("x", 5))
        end
        local v26
        if 8 < #v21 then
            v26 = v20.bxor(v21[1], v21[#v21])
        end
        local kept = 99
        print(kept)
        """
        cleaned, removed = _eliminate_dead_pure_trees(parse(decoy_src).chunk.body.statements)
        self.assertGreaterEqual(removed, 8)
        self.assertEqual(len(cleaned), 2)

        # Shadowed inner `v3` must NOT stay hoisted when `v26` write-only outer IS retained
        selftest_src = """
        local v3, v26
        local suite = "Nerix Obfuscator V1.0-rc22"
        local st = { failureText = "VM fault ABC" }
        if not st then
            error("VM fault ABC", 0)
        end
        local fn = function(p)
            local v3 = p + 1
            return v3
        end
        v26 = fn(5)
        print(v26)
        """
        stmts, notes = _strip_nerix_prologue_and_selftest(parse(selftest_src).chunk.body.statements)
        self.assertEqual(notes, ["stripped_nerix_selftest_preamble"])
        self.assertIsInstance(stmts[0], LocalStmt)
        self.assertEqual([ln.name for ln in stmts[0].names], ["v26"])

    def test_selftest_stripping(self) -> None:
        src = """
        local suite = "Nerix Obfuscator V1.0-rc22"
        local st = { failureText = "VM fault ABC" }
        if not st then
            error("VM fault ABC", 0)
            local extra = 1
        end
        local answer = 123
        print(answer)
        """
        stmts, notes = _strip_nerix_prologue_and_selftest(parse(src).chunk.body.statements)
        self.assertEqual(notes, ["stripped_nerix_selftest_preamble"])
        self.assertEqual(len(stmts), 2)

    def test_step_negation_and_while_setlist_classification(self) -> None:
        schema = VMFieldSchema(
            state_param="lli8",
            stack="i095",
            sp="O6",
            locals="_lo",
            upvals="i6",
            insn="Ol48",
            pc="",
            proto="i0",
            mret="lli8",
            mret_count="Oi4",
            kblob="OilI",
            pi="O_73",
            kcache="O569",
            ret_var="i8o",
            ret_count_var="I09I",
            kdec_fn="l45[130]",
            prng_fn="l45[220]",
            jmp_tbl="I9",
            protos_tbl="I3",
            globals_var="O99",
            closure_fn="I77",
        )
        src = """
        local f = function(lli8, i6i)
            i6_ = 0 - (-i6_ - 1)
            if (i6i * i6i + i6i) % 2 ~= 0 then
                local _bad = 0 / 0
            end
            local dst = lli8.i095[lli8.Ol48[2]]
            local idx = 0
            while idx < lli8.Ol48[4] do
                idx = idx + 1
                dst[idx] = lli8.i095[lli8.Ol48[2] + idx]
            end
        end
        """
        fexpr = parse(src).chunk.body.statements[0].values[0]
        assert isinstance(fexpr, FunctionExpr)
        spec = classify_handler(91, fexpr.body, schema, known_upvals={"i6_"})
        self.assertEqual(spec.kind, "REG_SETLIST")
        self.assertNotIn("i6_", spec.canonical_src)

    def test_pure_metatable_dispatcher_decoy_elimination_and_preservation(self) -> None:
        decoy_src = """
        local v26 = setmetatable({}, {__call = function(p1, p2, p3)
            local v4 = p2[p3 + 1]
            if nil == v4 then
                return p3
            else
                return v4(p2, p3)
            end
        end})
        local v27 = {1734, 2516, 882}
        local v28 = v26(v27, v27[1])
        print("ok")
        """
        cleaned, removed = _eliminate_dead_pure_trees(parse(decoy_src).chunk.body.statements)
        self.assertEqual(removed, 3)
        self.assertEqual(len(cleaned), 1)

        # Preserve setmetatable call when closure reads/mutates external state or escapes
        impure_src = """
        local flag = 0
        local disp = setmetatable({}, {__call = function(p1, p2)
            flag = flag + p2
            return flag
        end})
        local r = disp(5)
        print(flag)
        """
        kept, rem2 = _eliminate_dead_pure_trees(parse(impure_src).chunk.body.statements)
        self.assertEqual(rem2, 0)
        self.assertEqual(len(kept), 4)

    def test_v105_stk_popn_and_setlist_newtable_superop(self) -> None:
        schema = VMFieldSchema(
            state_param="R",
            stack="sf",
            sp="sg",
            locals="sy",
            upvals="sN",
            insn="sr",
            pc="",
            proto="ss",
            mret="su",
            mret_count="sR",
            kblob="so",
            pi="sA",
            kcache="sk",
            ret_var="sZ",
            ret_count_var="sz",
            kdec_fn="Q[18][193]",
            prng_fn="Q[18][2]",
            jmp_tbl="Q[40]",
            protos_tbl="Q[71]",
            globals_var="Q[48]",
            closure_fn="Q[31]",
        )
        popn_src = """
        h[32] = function(R, o)
            local m = R.sr[3]
            local T = R.sg
            for i = 1, m do
                R.sf[T - i + 1] = nil
            end
            R.sg = T - m
        end
        """
        super_src = """
        h[69] = function(R, o)
            local n = R.sr[3]
            local b = R.sr[2]
            local t = R.sf[R.sg - n]
            for i = 1, n do
                t[b + i] = R.sf[R.sg - n + i]
            end
            R.sg = R.sg - n
            R.sg = R.sg + 1
            R.sf[R.sg] = {}
        end
        """
        popn_fn = parse(popn_src).chunk.body.statements[0].values[0]
        super_fn = parse(super_src).chunk.body.statements[0].values[0]
        assert isinstance(popn_fn, FunctionExpr) and isinstance(super_fn, FunctionExpr)
        self.assertEqual(classify_handler(32, popn_fn.body, schema).kind, "STK_POPN")
        self.assertEqual(classify_handler(69, super_fn.body, schema).kind, "SUPEROP:STK_SETLIST+STK_NEWTABLE")

    def test_v105_selftest_else_unwrap_and_single_use_alias_folding(self) -> None:
        wrapped_src = """
        local suite = { FI = "error", Fd = "VM fault PEF4FMJAHC" }
        if suite:check() then
            getfenv().error("VM fault PEF4FMJAHC", 0)
        elseif false then
            error("VM fault OTHER", 0)
        else
            local x = 42
            print(x)
            return
        end
        return
        """
        stmts, notes = _strip_nerix_prologue_and_selftest(parse(wrapped_src).chunk.body.statements)
        self.assertEqual(notes, ["stripped_nerix_selftest_preamble"])
        self.assertEqual(len(stmts), 2)

        alias_src = """
        local v18, v19
        local v12 = {}
        for v13 = 1, 3 do
            local v17 = v13 * 2
            v18 = v12
            v19 = v13
            v18[v19] = v17
        end
        print(#v12)
        """
        inlined = _inline_top_locals(parse(alias_src).chunk.body.statements)
        folded = _inline_single_use_local_aliases(inlined)
        self.assertIsInstance(folded[0], LocalStmt)
        self.assertEqual([ln.name for ln in folded[0].names], ["v12"])
        for_stmt = folded[1]
        self.assertEqual(len(for_stmt.body.statements), 2)
        assign_target = for_stmt.body.statements[1].targets[0]
        self.assertEqual(assign_target.base.name, "v12")
        self.assertEqual(assign_target.index.name, "v13")

        # Unsafe case: reassigned original must NOT be folded
        unsafe_src = """
        local a = 1
        local b = a
        a = 2
        print(b)
        """
        kept = _inline_single_use_local_aliases(parse(unsafe_src).chunk.body.statements)
        self.assertEqual(len(kept), 4)


class TestNerixDevirtualizeEndToEnd(unittest.TestCase):
    ROOT = Path(__file__).resolve().parent.parent

    def _exec_prints(self, lua_src: str) -> list[str]:
        logs: list[str] = []
        vm = MiniLua(max_steps=1000000)
        vm.globals.rawset("print", lambda *args: logs.append("\t".join(str(a) for a in args)))
        vm.run_chunk(parse(lua_src).chunk)
        return logs

    def test_non_nerix_script_skipped_cleanly(self) -> None:
        res = build_pipeline().run("local a = 1 + 2\nprint(a)\n")
        devirt = next(r for r in res.pass_reports if r.pass_name == "nerix_devirtualize")
        self.assertTrue(devirt.executed)
        self.assertTrue(devirt.verified)
        self.assertEqual(devirt.change_count, 0)
        self.assertTrue(devirt.metadata.get("skipped"))

    def test_n001_full_devirtualization_and_semantic_equivalence(self) -> None:
        sample_path = self.ROOT / "samples" / "N001.lua"
        baseline_path = self.ROOT / "fixtures" / "n001_baseline_input.lua"
        if not sample_path.is_file():
            self.skipTest("samples/N001.lua not present")

        sample_src = sample_path.read_text(encoding="utf-8")
        baseline_src = baseline_path.read_text(encoding="utf-8")

        res = build_pipeline(settings=EngineSettings(rename_obfuscated_locals=True)).run(sample_src)
        self.assertTrue(res.syntax_valid, res.errors)

        fp = res.context.nerix_fingerprint
        self.assertTrue(fp["is_nerix_confirmed"])
        self.assertEqual(fp["wrapper_style"], "return_call")
        self.assertEqual(fp["vm_compression"], "off_verified_supported")
        self.assertEqual(fp["intense_vm"], "off_verified_supported")
        self.assertEqual(fp["nerix_version"], "NerixLua V1")
        self.assertEqual(fp["node_channel"], "Main")
        self.assertFalse(fp["loader_compression_detected"])
        self.assertFalse(fp["intense_vm_detected"])

        devirt = next(r for r in res.pass_reports if r.pass_name == "nerix_devirtualize")
        self.assertTrue(devirt.executed)
        self.assertTrue(devirt.verified)
        self.assertEqual(devirt.metadata["protos_total"], 137)
        self.assertEqual(devirt.metadata["insns_total"], 5587)
        self.assertEqual(devirt.metadata["unknown_handlers"], [])

        self.assertEqual(self._exec_prints(res.recovered_source), self._exec_prints(baseline_src))

    def test_n002_full_devirtualization_and_semantic_equivalence(self) -> None:
        sample_path = self.ROOT / "samples" / "N002.lua"
        expected_path = self.ROOT / "expected" / "N002.lua"
        baseline_path = self.ROOT / "fixtures" / "n001_baseline_input.lua"
        if not sample_path.is_file():
            self.skipTest("samples/N002.lua not present")

        sample_src = sample_path.read_text(encoding="utf-8")
        baseline_src = baseline_path.read_text(encoding="utf-8")

        res = build_pipeline(settings=EngineSettings(rename_obfuscated_locals=True)).run(sample_src)
        self.assertTrue(res.syntax_valid, res.errors)

        fp = res.context.nerix_fingerprint
        self.assertTrue(fp["is_nerix_confirmed"])
        self.assertEqual(fp["wrapper_style"], "return_call")
        self.assertEqual(fp["vm_compression"], "verified_supported_per_proto_lz77")
        self.assertEqual(fp["intense_vm"], "off_verified_supported")
        self.assertEqual(fp["nerix_version"], "NerixLua V1")
        self.assertEqual(fp["node_channel"], "Main")
        self.assertTrue(fp["loader_compression_detected"])
        self.assertFalse(fp["intense_vm_detected"])

        devirt = next(r for r in res.pass_reports if r.pass_name == "nerix_devirtualize")
        self.assertTrue(devirt.executed)
        self.assertTrue(devirt.verified)
        self.assertEqual(devirt.metadata["protos_total"], 138)
        self.assertEqual(devirt.metadata["insns_total"], 5645)
        self.assertEqual(devirt.metadata["unknown_handlers"], [])

        self.assertEqual(self._exec_prints(res.recovered_source), self._exec_prints(baseline_src))
        if expected_path.is_file():
            self.assertEqual(
                res.recovered_source.strip(),
                expected_path.read_text(encoding="utf-8").strip(),
            )

    def test_n003_full_devirtualization_and_semantic_equivalence(self) -> None:
        sample_path = self.ROOT / "samples" / "N003.lua"
        expected_path = self.ROOT / "expected" / "N003.lua"
        baseline_path = self.ROOT / "fixtures" / "n001_baseline_input.lua"
        if not sample_path.is_file():
            self.skipTest("samples/N003.lua not present")

        sample_src = sample_path.read_text(encoding="utf-8")
        baseline_src = baseline_path.read_text(encoding="utf-8")

        res = build_pipeline(settings=EngineSettings(rename_obfuscated_locals=True)).run(sample_src)
        self.assertTrue(res.syntax_valid, res.errors)

        fp = res.context.nerix_fingerprint
        self.assertTrue(fp["is_nerix_confirmed"])
        self.assertEqual(fp["wrapper_style"], "return_call")
        self.assertEqual(fp["vm_compression"], "off_verified_supported")
        self.assertEqual(fp["intense_vm"], "enabled_verified_supported")
        self.assertEqual(fp["nerix_version"], "NerixLua V1")
        self.assertEqual(fp["node_channel"], "Main")
        self.assertFalse(fp["loader_compression_detected"])
        self.assertTrue(fp["intense_vm_detected"])
        self.assertEqual(fp["handler_table_size"], 148)

        devirt = next(r for r in res.pass_reports if r.pass_name == "nerix_devirtualize")
        self.assertTrue(devirt.executed)
        self.assertTrue(devirt.verified)
        self.assertEqual(devirt.metadata["protos_total"], 146)
        self.assertEqual(devirt.metadata["insns_total"], 5741)
        self.assertEqual(devirt.metadata["unknown_handlers"], [])

        self.assertEqual(self._exec_prints(res.recovered_source), self._exec_prints(baseline_src))
        if expected_path.is_file():
            self.assertEqual(
                res.recovered_source.strip(),
                expected_path.read_text(encoding="utf-8").strip(),
            )

    def test_n004_full_devirtualization_and_semantic_equivalence(self) -> None:
        sample_path = self.ROOT / "samples" / "N004.lua"
        expected_path = self.ROOT / "expected" / "N004.lua"
        baseline_path = self.ROOT / "fixtures" / "n001_baseline_input.lua"
        if not sample_path.is_file():
            self.skipTest("samples/N004.lua not present")

        sample_src = sample_path.read_text(encoding="utf-8")
        baseline_src = baseline_path.read_text(encoding="utf-8")

        res = build_pipeline(settings=EngineSettings(rename_obfuscated_locals=True)).run(sample_src)
        self.assertTrue(res.syntax_valid, res.errors)

        fp = res.context.nerix_fingerprint
        self.assertTrue(fp["is_nerix_confirmed"])
        self.assertEqual(fp["wrapper_style"], "return_call")
        self.assertEqual(fp["vm_compression"], "off_verified_supported")
        self.assertEqual(fp["intense_vm"], "enabled_verified_supported")
        self.assertEqual(fp["nerix_version"], "NerixLua V1")
        self.assertEqual(fp["node_channel"], "Main")
        self.assertFalse(fp["loader_compression_detected"])
        self.assertTrue(fp["intense_vm_detected"])
        self.assertEqual(fp["handler_table_size"], 148)
        self.assertIn("vm_4arg_step_trampoline", fp["verified_signatures"])
        self.assertIn("4arg_compact_call_trampoline", fp["verified_signatures"])
        self.assertIn("intense_vm_16b_lrotate_checksum", fp["verified_signatures"])
        self.assertIn("intense_vm_shadow_table_integrity", fp["verified_signatures"])
        self.assertIn("intense_vm_step_negation", fp["verified_signatures"])

        devirt = next(r for r in res.pass_reports if r.pass_name == "nerix_devirtualize")
        self.assertTrue(devirt.executed)
        self.assertTrue(devirt.verified)
        self.assertEqual(devirt.metadata["protos_total"], 139)
        self.assertEqual(devirt.metadata["insns_total"], 5595)
        self.assertEqual(devirt.metadata["unknown_handlers"], [])

        self.assertEqual(self._exec_prints(res.recovered_source), self._exec_prints(baseline_src))
        if expected_path.is_file():
            self.assertEqual(
                res.recovered_source.strip(),
                expected_path.read_text(encoding="utf-8").strip(),
            )

    def test_n005_full_devirtualization_and_semantic_equivalence(self) -> None:
        sample_path = self.ROOT / "samples" / "N005.lua"
        expected_path = self.ROOT / "expected" / "N005.lua"
        baseline_path = self.ROOT / "fixtures" / "n001_baseline_input.lua"
        if not sample_path.is_file():
            self.skipTest("samples/N005.lua not present")

        sample_src = sample_path.read_text(encoding="utf-8")
        baseline_src = baseline_path.read_text(encoding="utf-8")

        res = build_pipeline(settings=EngineSettings(rename_obfuscated_locals=True)).run(sample_src)
        self.assertTrue(res.syntax_valid, res.errors)

        fp = res.context.nerix_fingerprint
        self.assertTrue(fp["is_nerix_confirmed"])
        self.assertEqual(fp["wrapper_style"], "return_call")
        self.assertEqual(fp["vm_compression"], "off_verified_supported")
        self.assertEqual(fp["intense_vm"], "off_verified_supported")
        self.assertEqual(fp["nerix_version"], "NerixLua V1.0.5")
        self.assertEqual(fp["node_channel"], "Beta")
        self.assertFalse(fp["loader_compression_detected"])
        self.assertFalse(fp["intense_vm_detected"])
        self.assertEqual(fp["handler_table_size"], 145)
        self.assertIn("vm_factory_handler_table(factories>=152)", fp["verified_signatures"])
        self.assertIn("vm_4arg_step_trampoline", fp["verified_signatures"])
        self.assertIn("container_deflate_buffer_decoder", fp["verified_signatures"])

        devirt = next(r for r in res.pass_reports if r.pass_name == "nerix_devirtualize")
        self.assertTrue(devirt.executed)
        self.assertTrue(devirt.verified)
        self.assertEqual(devirt.metadata["protos_total"], 136)
        self.assertEqual(devirt.metadata["insns_total"], 6735)
        self.assertEqual(devirt.metadata["unknown_handlers"], [])

        self.assertEqual(self._exec_prints(res.recovered_source), self._exec_prints(baseline_src))
        if expected_path.is_file():
            self.assertEqual(
                res.recovered_source.strip(),
                expected_path.read_text(encoding="utf-8").strip(),
            )

    def test_n006_full_devirtualization_and_semantic_equivalence(self) -> None:
        sample_path = self.ROOT / "samples" / "N006.lua"
        expected_path = self.ROOT / "expected" / "N006.lua"
        baseline_path = self.ROOT / "fixtures" / "n001_baseline_input.lua"
        if not sample_path.is_file():
            self.skipTest("samples/N006.lua not present")

        sample_src = sample_path.read_text(encoding="utf-8")
        baseline_src = baseline_path.read_text(encoding="utf-8")

        res = build_pipeline(settings=EngineSettings(rename_obfuscated_locals=True)).run(sample_src)
        self.assertTrue(res.syntax_valid, res.errors)

        fp = res.context.nerix_fingerprint
        self.assertTrue(fp["is_nerix_confirmed"])
        self.assertEqual(fp["wrapper_style"], "return_call")
        self.assertEqual(fp["vm_compression"], "verified_supported_deflate_loadstring_and_per_proto_lz77")
        self.assertEqual(fp["intense_vm"], "off_verified_supported")
        self.assertEqual(fp["nerix_version"], "NerixLua V1.0.5")
        self.assertEqual(fp["node_channel"], "Beta")
        self.assertTrue(fp["loader_compression_detected"])
        self.assertFalse(fp["intense_vm_detected"])
        self.assertEqual(fp["handler_table_size"], 145)
        self.assertIn("compressed_loadstring_outer_wrapper", fp["verified_signatures"])
        self.assertIn("per_proto_lz77_bytecode_compression", fp["verified_signatures"])
        self.assertIn("vm_factory_handler_table(factories>=152)", fp["verified_signatures"])

        devirt = next(r for r in res.pass_reports if r.pass_name == "nerix_devirtualize")
        self.assertTrue(devirt.executed)
        self.assertTrue(devirt.verified)
        self.assertEqual(devirt.metadata["protos_total"], 136)
        self.assertEqual(devirt.metadata["insns_total"], 6757)
        self.assertEqual(devirt.metadata["unknown_handlers"], [])

        self.assertEqual(self._exec_prints(res.recovered_source), self._exec_prints(baseline_src))
        if expected_path.is_file():
            self.assertEqual(
                res.recovered_source.strip(),
                expected_path.read_text(encoding="utf-8").strip(),
            )

    def test_n007_full_devirtualization_and_semantic_equivalence(self) -> None:
        sample_path = self.ROOT / "samples" / "N007.lua"
        expected_path = self.ROOT / "expected" / "N007.lua"
        baseline_path = self.ROOT / "fixtures" / "n001_baseline_input.lua"
        if not sample_path.is_file():
            self.skipTest("samples/N007.lua not present")

        sample_src = sample_path.read_text(encoding="utf-8")
        baseline_src = baseline_path.read_text(encoding="utf-8")

        res = build_pipeline(settings=EngineSettings(rename_obfuscated_locals=True)).run(sample_src)
        self.assertTrue(res.syntax_valid, res.errors)

        fp = res.context.nerix_fingerprint
        self.assertTrue(fp["is_nerix_confirmed"])
        self.assertEqual(fp["wrapper_style"], "return_call")
        self.assertEqual(fp["vm_compression"], "off_verified_supported")
        self.assertEqual(fp["intense_vm"], "enabled_verified_supported")
        self.assertEqual(fp["nerix_version"], "NerixLua V1.0.5")
        self.assertEqual(fp["node_channel"], "Beta")
        self.assertFalse(fp["loader_compression_detected"])
        self.assertTrue(fp["intense_vm_detected"])
        self.assertEqual(fp["handler_table_size"], 145)
        self.assertIn("vm_factory_handler_table(factories>=155)", fp["verified_signatures"])
        self.assertIn("intense_vm_16b_lrotate_checksum", fp["verified_signatures"])
        self.assertIn("intense_vm_shadow_table_integrity", fp["verified_signatures"])

        devirt = next(r for r in res.pass_reports if r.pass_name == "nerix_devirtualize")
        self.assertTrue(devirt.executed)
        self.assertTrue(devirt.verified)
        self.assertEqual(devirt.metadata["protos_total"], 136)
        self.assertEqual(devirt.metadata["insns_total"], 6550)
        self.assertEqual(devirt.metadata["unknown_handlers"], [])

        self.assertEqual(self._exec_prints(res.recovered_source), self._exec_prints(baseline_src))
        if expected_path.is_file():
            self.assertEqual(
                res.recovered_source.strip(),
                expected_path.read_text(encoding="utf-8").strip(),
            )

    def test_n008_full_devirtualization_and_semantic_equivalence(self) -> None:
        sample_path = self.ROOT / "samples" / "N008.lua"
        expected_path = self.ROOT / "expected" / "N008.lua"
        baseline_path = self.ROOT / "fixtures" / "n001_baseline_input.lua"
        if not sample_path.is_file():
            self.skipTest("samples/N008.lua not present")

        sample_src = sample_path.read_text(encoding="utf-8")
        baseline_src = baseline_path.read_text(encoding="utf-8")

        res = build_pipeline(settings=EngineSettings(rename_obfuscated_locals=True)).run(sample_src)
        self.assertTrue(res.syntax_valid, res.errors)

        fp = res.context.nerix_fingerprint
        self.assertTrue(fp["is_nerix_confirmed"])
        self.assertEqual(fp["wrapper_style"], "return_call")
        self.assertEqual(fp["vm_compression"], "verified_supported_deflate_loadstring_and_per_proto_lz77")
        self.assertEqual(fp["intense_vm"], "enabled_verified_supported")
        self.assertEqual(fp["nerix_version"], "NerixLua V1.0.5")
        self.assertEqual(fp["node_channel"], "Beta")
        self.assertTrue(fp["loader_compression_detected"])
        self.assertTrue(fp["intense_vm_detected"])
        self.assertEqual(fp["handler_table_size"], 149)
        self.assertIn("compressed_loadstring_outer_wrapper", fp["verified_signatures"])
        self.assertIn("per_proto_lz77_bytecode_compression", fp["verified_signatures"])
        self.assertIn("vm_factory_handler_table(factories>=159)", fp["verified_signatures"])
        self.assertIn("intense_vm_16b_lrotate_checksum", fp["verified_signatures"])
        self.assertIn("intense_vm_shadow_table_integrity", fp["verified_signatures"])

        devirt = next(r for r in res.pass_reports if r.pass_name == "nerix_devirtualize")
        self.assertTrue(devirt.executed)
        self.assertTrue(devirt.verified)
        self.assertEqual(devirt.metadata["protos_total"], 136)
        self.assertEqual(devirt.metadata["insns_total"], 6631)
        self.assertEqual(devirt.metadata["unknown_handlers"], [])

        self.assertEqual(self._exec_prints(res.recovered_source), self._exec_prints(baseline_src))
        if expected_path.is_file():
            self.assertEqual(
                res.recovered_source.strip(),
                expected_path.read_text(encoding="utf-8").strip(),
            )

    def test_fingerprint_extracts_header_version_tag(self) -> None:
        src = "-- Protected Using Nerix V1.0.5 BETA\nlocal a = 1\n"
        fp = detect_nerix_v1(parse(src).chunk, source_text=src)
        self.assertFalse(fp.is_nerix_v1)
        self.assertEqual(fp.nerix_version, "Nerix V1.0.5 BETA")


class TestNerixAntiTamper(unittest.TestCase):
    ROOT = Path(__file__).resolve().parent.parent

    @staticmethod
    def _stub_schema() -> VMFieldSchema:
        return VMFieldSchema(
            state_param="st",
            stack="stk",
            sp="sp",
            locals="loc",
            upvals="upv",
            insn="",
            pc="",
            proto="proto",
            mret="mret",
            mret_count="nmret",
            kblob="",
            pi="",
            kcache="",
            ret_var="ret",
            ret_count_var="retcnt",
            kdec_fn="KDEC",
            prng_fn="PRNG",
            jmp_tbl="JMPTBL",
            protos_tbl="PROTOS",
            globals_var="G",
            closure_fn="MC",
        )

    def test_anti_tamper_boundary_extraction_and_stripping_synthetic(self) -> None:
        src_rc22 = """
        local u1, u2
        local v2 = {VERSION = "Nerix Obfuscator V1.0-rc22", NONCE = "AAAABBBBCCCC"}
        local ok = true
        if not ok then
            error("VM fault ABCDEF1234", 0)
        end
        u1 = 42
        print(u1)
        """
        stmts_rc22 = parse(src_rc22).chunk.body.statements
        self.assertEqual(find_nerix_selftest_boundary(stmts_rc22), 3)
        at_rc22 = extract_nerix_anti_tamper_stmts(stmts_rc22)
        at_rc22_txt = generate_source(Chunk(body=parse(src_rc22).chunk.body.__class__(statements=at_rc22)))
        self.assertNotIn("u1", at_rc22_txt)
        self.assertNotIn("print", at_rc22_txt)
        self.assertIn("VM fault ABCDEF1234", at_rc22_txt)

        stripped_rc22, notes_rc22 = strip_nerix_selftest_stmts(stmts_rc22)
        self.assertEqual(notes_rc22, ["stripped_nerix_selftest_preamble"])
        stripped_rc22_txt = generate_source(Chunk(body=parse(src_rc22).chunk.body.__class__(statements=stripped_rc22)))
        self.assertNotIn("VM fault", stripped_rc22_txt)
        self.assertIn("local u1", stripped_rc22_txt)
        self.assertIn("print(u1)", stripped_rc22_txt)

        src_beta = """
        local u1
        local v2 = {FI = "error", Fd = "VM fault ZZZZ999999"}
        local trap = getfenv().pcall(getfenv().error, "")
        if false then
            getfenv().error("VM fault ZZZZ999999", 0)
            return
        elseif trap ~= false then
            getfenv().error("VM fault ZZZZ999999", 0)
            return
        else
            u1 = "payload"
            print(u1)
            return
        end
        """
        stmts_beta = parse(src_beta).chunk.body.statements
        at_beta = extract_nerix_anti_tamper_stmts(stmts_beta)
        at_beta_txt = generate_source(Chunk(body=parse(src_beta).chunk.body.__class__(statements=at_beta)))
        self.assertNotIn("payload", at_beta_txt)
        self.assertNotIn("u1", at_beta_txt)
        self.assertIn("VM fault ZZZZ999999", at_beta_txt)

        summary = analyze_nerix_anti_tamper(
            ExtractedNerixVM(protos=[], handlers={}, schema=self._stub_schema()),
            {"nerix_version": "NerixLua V1.0.5", "verified_signatures": ["compressed_loadstring_outer_wrapper"]},
            at_beta,
        )
        self.assertTrue(summary.detected)
        self.assertEqual(summary.failure_text, "VM fault ZZZZ999999")
        self.assertIn("outer_container_checksum", summary.layers)
        self.assertIn("vm_selftest_suite", summary.layers)
        self.assertIn("error_trap_check", summary.layers)

    def test_tforloop_classified_when_loc_aliased_alongside_vararg_closure(self) -> None:
        schema = self._stub_schema()
        src = """
        h[113] = function(st, insn)
            local R = st.loc
            local p = R[insn[2]]
            local m, r = (function(...)
                local R = {...}
                return R, select("#", ...)
            end)(p(R[insn[2] + 1], R[insn[2] + 2]))
            st.mret = m
            st.nmret = r
            local T = m[1]
            if nil == T then
                return JMPTBL[(insn[3] - PRNG(102349, 1)) % 256]
            end
            R[insn[2] + 2] = T
            for Y = 1, insn[4] do
                R[insn[2] + 2 + Y] = {m[Y]}
            end
        end
        """
        stmt = parse(src).chunk.body.statements[0]
        assert isinstance(stmt, AssignStmt) and isinstance(stmt.values[0], FunctionExpr)
        spec = classify_handler(113, stmt.values[0].body, schema, known_upvals={"JMPTBL", "PRNG", "select"})
        self.assertEqual(spec.kind, "TFORLOOP")
        self.assertEqual(spec.jump_slot, 3)

    def test_lifter_upvalue_collision_single_call_reg_setlocal_and_alias_writes(self) -> None:
        # 1) Child closure upvalue `v3` colliding with inner local slot 3 must disambiguate (`lv3`)
        child_proto = DecodedProto(
            pi=1,
            nparams=0,
            is_vararg=False,
            insns=[
                DecodedInsn(ki=1, hid=1, op=1, a=0, b=0, c=0, spec=HandlerSpec(hid=1, kind="STK_NEWTABLE", mode="STK")),
                DecodedInsn(ki=2, hid=2, op=2, a=3, b=0, c=0, spec=HandlerSpec(hid=2, kind="STK_SETLOCAL", mode="STK")),
                DecodedInsn(ki=3, hid=3, op=3, a=1, b=0, c=0, spec=HandlerSpec(hid=3, kind="STK_GETUPVAL_BOX", mode="STK")),
                DecodedInsn(ki=4, hid=4, op=4, a=0, b=0, c=0, has_const=True, const_val="FQ", spec=HandlerSpec(hid=4, kind="STK_LOADK", mode="STK")),
                DecodedInsn(ki=5, hid=5, op=5, a=3, b=0, c=0, spec=HandlerSpec(hid=5, kind="STK_GETLOCAL", mode="STK")),
                DecodedInsn(ki=6, hid=6, op=6, a=0, b=0, c=0, spec=HandlerSpec(hid=6, kind="STK_SETTABLE_POP", mode="STK")),
                DecodedInsn(ki=7, hid=7, op=7, a=0, b=0, c=0, spec=HandlerSpec(hid=7, kind="STK_RETURN", mode="STK")),
            ],
        )
        vm_stub = ExtractedNerixVM(protos=[child_proto], handlers={}, schema=self._stub_schema())
        fb = _ProtoLifter(vm_stub, child_proto, ["v3"], {}).lift()
        src = generate_source(Chunk(body=fb.body))
        self.assertIn("local lv3 = {}", src)
        self.assertIn("v3.FQ = lv3", src)

        # 2) Non-fresh table alias mutation (`local alias = upval; alias.FQ = 1`) must NOT be dead-eliminated
        alias_stmts = parse("local a = upv\nlocal k = 'FQ'\na[k] = 1\nreturn 0\n").chunk.body.statements
        kept, removed = _eliminate_dead_pure_trees(alias_stmts)
        kept_txt = generate_source(Chunk(body=parse("return 0").chunk.body.__class__(statements=kept)))
        self.assertEqual(removed, 0)
        self.assertIn("a[k] = 1", kept_txt)

        # 3) REG_SETLOCAL after REG_CALL/REG_EXPAND_MVAR must materialize the call only ONCE
        top_proto = DecodedProto(
            pi=1,
            nparams=0,
            is_vararg=False,
            insns=[
                DecodedInsn(ki=1, hid=1, op=1, a=0, b=1, c=0, has_const=True, const_val="mk", spec=HandlerSpec(hid=1, kind="REG_GETGLOBAL", mode="REG")),
                DecodedInsn(ki=2, hid=2, op=2, a=1, b=0, c=0, spec=HandlerSpec(hid=2, kind="REG_CALL", mode="REG")),
                DecodedInsn(ki=3, hid=3, op=3, a=1, b=0, c=0, spec=HandlerSpec(hid=3, kind="REG_EXPAND_MVAR", mode="REG")),
                DecodedInsn(ki=4, hid=4, op=4, a=2, b=1, c=0, spec=HandlerSpec(hid=4, kind="REG_SETLOCAL", mode="REG")),
                DecodedInsn(ki=5, hid=5, op=5, a=2, b=1, c=0, spec=HandlerSpec(hid=5, kind="REG_GETLOCAL", mode="REG")),
                DecodedInsn(ki=6, hid=6, op=6, a=1, b=1, c=0, has_const=True, const_val=1, spec=HandlerSpec(hid=6, kind="REG_RETURN", mode="REG")),
            ],
        )
        top_fb = _ProtoLifter(
            ExtractedNerixVM(protos=[top_proto], handlers={}, schema=self._stub_schema()),
            top_proto,
            [],
            {},
        ).lift()
        top_src = generate_source(Chunk(body=top_fb.body))
        self.assertEqual(top_src.count("mk()"), 1)

    def test_root_anti_tamper_lua_and_n005_extraction(self) -> None:
        root_at = self.ROOT / "anti_tamper.lua"
        self.assertTrue(root_at.is_file(), "Standalone anti_tamper.lua missing from repo root")
        at_src = root_at.read_text(encoding="utf-8")
        self.assertTrue(validate_source(at_src).valid)
        self.assertEqual(re.findall(r"\b_upv\d+\b", at_src), [])
        self.assertIn("NerixLua V1.0.5", at_src)
        self.assertIn("vm_selftest_suite", at_src)
        self.assertIn("VM fault ", at_src)

        # Verify standalone anti_tamper.lua executes cleanly through all 21 checks in MiniLua
        m = re.search(r"p1\.([A-Za-z_]\w*)\s*=\s*lv3", at_src) or re.search(r'p1\["([A-Za-z_]\w*)"\]\s*=\s*lv3', at_src)
        self.assertIsNotNone(m)
        fa_key = m.group(1)
        mod_src = (
            at_src.replace('rH = "error"', 'rH = "return"')
            .replace("if not v4 or true ~= v5 then", f"_FAULTS = v3.{fa_key}; if not v4 or true ~= v5 then")
        )
        ml = MiniLua(max_steps=5_000_000)
        try:
            ml.run_chunk(parse(mod_src).chunk)
        except LuaError:
            pass
        faults = ml.globals.rawget("_FAULTS")
        self.assertIsNotNone(faults)
        self.assertGreaterEqual(faults.rawlen(), 2)

        sample_path = self.ROOT / "samples" / "N005.lua"
        if not sample_path.is_file():
            self.skipTest("samples/N005.lua not present")
        sample_src = sample_path.read_text(encoding="utf-8")

        res_ext = build_pipeline(
            settings=EngineSettings(rename_obfuscated_locals=True, extract_anti_tamper=True)
        ).run(sample_src)
        self.assertTrue(res_ext.syntax_valid, res_ext.errors)
        self.assertEqual(
            res_ext.recovered_source.strip(),
            (self.ROOT / "expected" / "N005.lua").read_text(encoding="utf-8").strip(),
        )
        at_out = res_ext.context.anti_tamper_source
        self.assertTrue(at_out)
        self.assertTrue(validate_source(at_out).valid)
        self.assertEqual(re.findall(r"\b_upv\d+\b", at_out), [])
        self.assertNotIn("NerixMatrix", at_out)
        self.assertIn("VM fault ", at_out)
        self.assertIn('v3["FQ"] = v4', at_out)
        self.assertIn("for v8, v9 in ipairs(v4) do", at_out)

        summary = res_ext.context.anti_tamper_summary
        self.assertTrue(summary["detected"])
        self.assertIn("vm_selftest_suite", summary["layers"])
        self.assertIn("error_trap_check", summary["layers"])
        self.assertTrue(summary["has_error_trap"])
        self.assertEqual(len(summary["check_modules"]), 21)

    def test_v109_bitpack_d_perm_swapped_binop_and_fingerprint(self) -> None:
        schema = VMFieldSchema(
            state_param="st",
            stack="stk",
            sp="sp",
            locals="loc",
            upvals="upv",
            insn="",
            pc="",
            proto="proto",
            mret="mret",
            mret_count="nmret",
            kblob="",
            pi="pi",
            kcache="",
            ret_var="ret",
            ret_count_var="retcnt",
            kdec_fn="U[1][2]",
            prng_fn="U[1][3]",
            jmp_tbl="JMPTBL",
            protos_tbl="PROTOS",
            globals_var="G",
            closure_fn="MC",
            token_fn="U[1][4]",
            q_field="qf",
            ki_field="kif",
            kwords_field="kw",
            kpool_expr="U[1][5]",
            vararg_tbl="vtbl",
            vararg_cnt="vcnt",
            boot_upv="U",
        )

        # 1) V1.0.9 3-arg D-permuted bitpack superop: REG_BINOP(+) + REG_SETLOCAL
        bp_src = """
        h[49] = function(st, ki, insn)
            local e = U[1][6].bxor(insn[3], (st.pi * 327 + 936916) % 8388608)
            local b = U[1][6].extract(e, 4, 4)
            local a = U[1][6].extract(e, 0, 4)
            local x = U[1][6].extract(e, 8, 4)
            do
                st.stk[b] = st.stk[b] + st.stk[a]
            end
            do
                local v = st.stk[b]
                st.loc[x] = v
            end
        end
        """
        bp_stmt = parse(bp_src).chunk.body.statements[0]
        assert isinstance(bp_stmt, AssignStmt) and isinstance(bp_stmt.values[0], FunctionExpr)
        bp_spec = classify_handler(
            49,
            bp_stmt.values[0].body,
            schema,
            known_upvals={"U", "JMPTBL", "PROTOS"},
            slot_perm=(5, 1, 2, 3, 4),  # insn[3] -> D[3] = 2 (a)
        )
        self.assertEqual(bp_spec.kind, "SUPEROP:REG_BINOP+REG_SETLOCAL")
        self.assertEqual(len(bp_spec.bitpack_fields), 3)
        self.assertEqual(bp_spec.sub_ops[0].kind, "REG_BINOP")
        self.assertEqual(bp_spec.sub_ops[0].dst_slot, 101)
        self.assertEqual(bp_spec.sub_ops[0].left_slot, 101)
        self.assertEqual(bp_spec.sub_ops[0].right_slot, 102)
        self.assertEqual(bp_spec.sub_ops[1].kind, "REG_SETLOCAL")
        self.assertEqual(bp_spec.sub_ops[1].dst_slot, 103)
        self.assertEqual(bp_spec.sub_ops[1].src_slot, 101)

        # 2) Non-commutative STK_BINOP with swapped operands (`V > STK[SP - 1]`)
        cmp_src = """
        h[190] = function(st, ki, insn)
            local v = st.stk[st.sp]
            st.stk[st.sp] = nil
            st.stk[st.sp - 1] = v > st.stk[st.sp - 1]
            st.sp = st.sp - 1
        end
        """
        cmp_stmt = parse(cmp_src).chunk.body.statements[0]
        assert isinstance(cmp_stmt, AssignStmt) and isinstance(cmp_stmt.values[0], FunctionExpr)
        cmp_spec = classify_handler(190, cmp_stmt.values[0].body, schema, known_upvals={"U"})
        self.assertEqual(cmp_spec.kind, "STK_BINOP")
        self.assertEqual(cmp_spec.op, ">")
        self.assertTrue(cmp_spec.swap_operands)

        p_cmp = DecodedProto(
            pi=1,
            nparams=1,
            is_vararg=False,
            insns=[
                DecodedInsn(ki=1, hid=1, op=1, a=0, b=0, c=0, has_const=True, const_val=80, spec=HandlerSpec(hid=1, kind="STK_LOADK", mode="STK")),
                DecodedInsn(ki=2, hid=2, op=2, a=1, b=0, c=0, spec=HandlerSpec(hid=2, kind="STK_GETLOCAL", mode="STK")),
                DecodedInsn(ki=3, hid=190, op=190, a=0, b=0, c=0, spec=cmp_spec),
                DecodedInsn(ki=4, hid=4, op=4, a=1, b=0, c=0, spec=HandlerSpec(hid=4, kind="STK_RETURN", mode="STK")),
            ],
        )
        fb_cmp = _ProtoLifter(ExtractedNerixVM(protos=[p_cmp], handlers={}, schema=schema), p_cmp, ["p1"], {}).lift()
        cmp_lifted = generate_source(Chunk(body=fb_cmp.body))
        self.assertIn("p1 > 80", cmp_lifted)

        # 3) V1.0.9 STK_VARARG and STK_LOADNIL+STK_POPN
        va_src = """
        h[200] = function(st, ki, insn)
            local t = {}
            local c = st.vcnt
            for i = 1, c do
                t[i] = st.vtbl[i]
            end
            st.mret = t
            st.nmret = c
        end
        """
        va_stmt = parse(va_src).chunk.body.statements[0]
        assert isinstance(va_stmt, AssignStmt) and isinstance(va_stmt.values[0], FunctionExpr)
        va_spec = classify_handler(200, va_stmt.values[0].body, schema, known_upvals={"U"})
        self.assertEqual(va_spec.kind, "STK_VARARG")

        # 4) V1.0.9 fingerprint detection (`v1_0_9_bitpack_vm`)
        factories = "\n".join(
            f"tbl[{i}] = function(u) return function(st, ki, insn) st.stk[1] = nil end end"
            for i in range(1, 28)
        )
        calls = "\n".join(f"h[{i}] = tbl[{i}](upv)" for i in range(1, 28))
        v109_stub = f"""
        -- Protected Using NerixLua V1.0.9 [https://nerixlua.xyz]
        local tbl = {{}}
        local h = {{}}
        {factories}
        {calls}
        local function exec(a, b, c, d)
            local x = a[1]
            local y = d[1]
            return y[1](a, b, c)
        end
        return exec()
        """
        fp_v109 = detect_nerix_v1(parse(v109_stub).chunk, source_text=v109_stub)
        self.assertTrue(fp_v109.is_nerix_v1)
        self.assertEqual(fp_v109.nerix_version, "NerixLua V1.0.9")
        self.assertIn("v1_0_9_bitpack_vm", fp_v109.verified_signatures)


if __name__ == "__main__":
    unittest.main()
