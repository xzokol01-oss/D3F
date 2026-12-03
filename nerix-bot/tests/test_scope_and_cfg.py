"""Tests for lexical scope binding, upvalue analysis, and CFG construction."""

from __future__ import annotations

import unittest

from core.analysis.scope import analyze_scopes
from core.intermediate.cfg import build_cfg
from core.parser import parse


class TestScopeAndCFG(unittest.TestCase):
    def test_local_initializer_shadows_only_after_rhs(self) -> None:
        src = """
        local x = 10
        do
            local x = x + 1
            print(x)
        end
        print(x)
        """
        scope = analyze_scopes(parse(src).chunk)
        vars_by_id = list(scope.variables.values())
        self.assertEqual(len(vars_by_id), 2)
        outer_x, inner_x = vars_by_id[0], vars_by_id[1]
        # Outer x is read inside `local x = x + 1` AND `print(x)`
        self.assertEqual(outer_x.reads, 2)
        self.assertEqual(inner_x.reads, 1)

    def test_repeat_until_condition_sees_body_locals(self) -> None:
        src = """
        local n = 0
        repeat
            local done = n >= 3
            n = n + 1
        until done
        """
        scope = analyze_scopes(parse(src).chunk)
        self.assertEqual(scope.global_reads, {})
        done_sym = [v for v in scope.variables.values() if v.name == "done"][0]
        self.assertEqual(done_sym.reads, 1)

    def test_upvalues_and_closure_boundaries(self) -> None:
        src = """
        local secret = 42
        local count = 0
        local function inc(delta)
            count = count + delta
            return secret + count
        end
        """
        scope = analyze_scopes(parse(src).chunk)
        by_name = {v.name: v for v in scope.variables.values()}
        self.assertTrue(by_name["secret"].is_upvalue)
        self.assertEqual(by_name["secret"].upvalue_writes, 0)
        self.assertTrue(by_name["count"].is_upvalue)
        self.assertEqual(by_name["count"].upvalue_writes, 1)
        self.assertFalse(by_name["delta"].is_upvalue)

    def test_cfg_unreachable_blocks_and_dispatcher_detection(self) -> None:
        src = """
        local function f(state)
            while state ~= 0 do
                if state == 1 then state = 2
                elseif state == 2 then state = 3
                elseif state == 3 then state = 4
                elseif state == 4 then state = 5
                elseif state == 5 then state = 6
                elseif state == 6 then state = 0
                end
            end
            return state
        end
        """
        cfg = build_cfg(parse(src).chunk)
        self.assertEqual(len(cfg.functions), 2)
        fn_cfg = cfg.functions[1]
        self.assertEqual(fn_cfg.unreachable_block_ids, [])
        self.assertGreaterEqual(len(fn_cfg.dispatcher_candidates), 1)
        kinds = {c["kind"] for c in fn_cfg.dispatcher_candidates}
        self.assertIn("while_state_dispatcher_candidate", kinds)

    def test_cfg_does_not_flag_returning_if_chain_as_unreachable(self) -> None:
        src = """
        local function classify(x)
            if x > 10 then
                return "big"
            elseif x == 10 then
                return "eq"
            else
                return "small"
            end
        end
        """
        cfg = build_cfg(parse(src).chunk)
        self.assertEqual(cfg.functions[1].unreachable_block_ids, [])


if __name__ == "__main__":
    unittest.main()
