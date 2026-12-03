"""Tests for individual deobfuscation passes and semantic safety guarantees."""

from __future__ import annotations

import unittest

from config.settings import EngineSettings
from deobfuscation.passes import build_pipeline


class TestDeobfuscationPasses(unittest.TestCase):
    def _run(self, source: str, *, rename: bool = False) -> str:
        res = build_pipeline(settings=EngineSettings(rename_obfuscated_locals=rename)).run(source)
        self.assertTrue(res.syntax_valid, res.errors)
        return res.recovered_source

    def test_string_recovery_and_shadow_safety(self) -> None:
        recovered = self._run(
            r'print("\072\x69", string.char(65, 66), string.reverse("cba"), table.concat({"x", "y"}, "-"))'
        )
        self.assertEqual(recovered.strip(), 'print("Hi", "AB", "abc", "x-y")')

        # Shadowed `string` global must NOT be folded!
        shadowed = self._run("local string = { char = function(n) return n end }\nprint(string.char(65))")
        self.assertIn("string.char(65)", shadowed)

    def test_constant_folding_and_lua_equality(self) -> None:
        recovered = self._run(
            "local a = 2 + 3 * 4\nlocal b = bit32.bxor(0xFF, 0x0F)\nprint(a, b, 1 == true, 'a' .. 'b')"
        )
        self.assertEqual(recovered.strip(), 'print(14, 240, false, "ab")')

        # Mutable local must NOT be propagated
        mutable = self._run("local x = 1\nx = 2\nprint(x)")
        self.assertIn("local x = 1", mutable)
        self.assertIn("print(x)", mutable)

    def test_table_constant_lookup_and_mutation_safety(self) -> None:
        safe = self._run('local pool = { "one", "two", "three" }\nprint(pool[2])')
        self.assertEqual(safe.strip(), 'print("two")')

        # Mutated table must NOT be constant-folded
        mutated = self._run('local pool = { "one", "two" }\npool[2] = "changed"\nprint(pool[2])')
        self.assertIn("pool[2]", mutated)

        # Escaped table must NOT be constant-folded
        escaped = self._run('local pool = { "one", "two" }\nmutate(pool)\nprint(pool[2])')
        self.assertIn("pool[2]", escaped)

    def test_short_circuit_preserves_multiret(self) -> None:
        recovered = self._run("local function f() return 1, 2 end\nreturn true and f()")
        self.assertIn("return (f())", recovered)

        false_branch = self._run("print(false and side_effect())")
        self.assertEqual(false_branch.strip(), "print(false)")

    def test_control_flow_pruning_and_label_safety(self) -> None:
        pruned = self._run(
            """
            local function test()
                if false then
                    print("dead")
                else
                    return 99
                end
            end
            print(test())
            """
        )
        self.assertNotIn("dead", pruned)
        self.assertIn("return 99", pruned)

        # Preserve code after return if reachable via goto label
        goto_safe = self._run(
            """
            local function test(flag)
                if flag then
                    goto target
                end
                do return 1 end
                ::target::
                return 2
            end
            return test(true)
            """
        )
        self.assertIn("::target::", goto_safe)
        self.assertIn("return 2", goto_safe)

    def test_variable_renaming_and_side_effect_preservation(self) -> None:
        src = """
        local lIlIlI = unknown_call()
        local _0x12af = { 1, 2 }
        local l1l1l1 = 10 + 20
        print(_0x12af, l1l1l1)
        """
        recovered = self._run(src, rename=True)
        # unknown_call() has potential side effects so its unused local is preserved safely
        self.assertIn("unknown_call()", recovered)
        self.assertNotIn("lIlIlI", recovered)
        self.assertNotIn("_0x12af", recovered)
        self.assertIn("print(", recovered)
        self.assertIn("30", recovered)


if __name__ == "__main__":
    unittest.main()
