"""Regressions for sealed v1.1 constants, descriptor aliases and extraction."""

from pathlib import Path
import re
import unittest

from config.settings import EngineSettings
from core.analysis.scope import analyze_scopes
from core.analysis.validator import validate_source
from core.ast.nodes import FunctionExpr
from core.parser import parse
from deobfuscation.nerix.anti_tamper import (
    detach_sealed_vm_callbacks, extract_nerix_anti_tamper_stmts,
)
from deobfuscation.nerix.minilua import MiniLua
from deobfuscation.nerix.opcodes import _normalize_src, _classify_canonical_chunk
from deobfuscation.passes import build_pipeline
from formatter.generator import generate_source
from tests import test_nerix_deobf as legacy_tests


class TestDescriptorAliases(unittest.TestCase):
    def test_hoisted_method_descriptor_aliases_and_permutations(self):
        schema = legacy_tests.TestNerixAntiTamper._stub_schema()
        for alias in ("descriptor", "H", "renamed_descriptor"):
            for slots in ((9, 15, 25, 10, 8), (31, 7, 23, 12, 19)):
                with self.subTest(alias=alias, slots=slots):
                    _, key, obj, dst, _ = slots
                    source = f"""return function(st, ki, words)
                        local {alias}, value, target
                        {alias} = words
                        value = KDEC({alias}[{key}] - 17, st)
                        target = st.stk[{alias}[{obj}]]
                        st.stk[{alias}[{dst}]] = target[value]
                        st.stk[{alias}[{dst}] + 1] = target
                    end"""
                    fn = parse(source).chunk.body.statements[0].values[0]
                    self.assertIsInstance(fn, FunctionExpr)
                    canonical = _normalize_src(
                        fn.body.body, "st", schema, slot_perm=slots,
                        ki_param="ki", insn_param="words",
                    )
                    spec = _classify_canonical_chunk(1, canonical)
                    self.assertEqual(spec.kind, "REG_SELF_K", canonical)
                    self.assertIn("INSN[3]", canonical)
                    self.assertIn("INSN[4]", canonical)


class TestStandaloneSealedSuite(unittest.TestCase):
    def test_detaches_only_complete_handshake_and_keeps_guards(self):
        first, second = "q" + "a" * 48, "q" + "b" * 48
        source = f"""
            local suite = {{}}
            suite._pauseCheck = function() end
            local holder = {{_pauseCheck = suite._pauseCheck}}
            local a, b = 11, 12
            if not ok then failure() end
            if not trap_ok then failure() end
            {first}(a, b)
            {second}()
            print("payload")
        """
        statements = parse(source).chunk.body.statements
        extracted = extract_nerix_anti_tamper_stmts(statements)
        detached = detach_sealed_vm_callbacks(extracted)
        from core.ast.nodes import Block, Chunk
        text = generate_source(Chunk(body=Block(statements=detached)))
        self.assertNotIn(first, text)
        self.assertNotIn(second, text)
        self.assertNotIn("payload", text)
        self.assertEqual(text.count('error("Nerix anti-tamper check failed")'), 2)
        # Detachment must neither mutate the preserved preamble nor remove a
        # similarly shaped payload without the suite's complete handshake.
        self.assertEqual(len(detached), len(extracted) - 2)
        incomplete = statements[:-2]
        self.assertIs(detach_sealed_vm_callbacks(incomplete), incomplete)


class TestV11Samples(unittest.TestCase):
    ROOT = Path(__file__).resolve().parent.parent

    @classmethod
    def setUpClass(cls):
        cls.results = {}
        for path in sorted((cls.ROOT / "v1.1samples").glob("*.lua")):
            cls.results[path.stem] = build_pipeline(
                settings=EngineSettings(extract_anti_tamper=True)
            ).run(path.read_text(encoding="utf-8"))

    def test_all_samples_recover_and_extract_without_bootstrap_globals(self):
        self.assertEqual(set(self.results), {f"sample{i}" for i in range(1, 5)})
        for name, result in self.results.items():
            with self.subTest(sample=name):
                report = next(r for r in result.pass_reports if r.pass_name == "nerix_devirtualize")
                self.assertTrue(report.verified, report.unresolved)
                self.assertEqual(report.metadata["unknown_handlers"], [])
                self.assertTrue(result.syntax_valid)
                source = result.context.anti_tamper_source
                self.assertTrue(source)
                self.assertTrue(validate_source(source).valid)
                self.assertEqual(len(result.context.anti_tamper_summary["check_modules"]), 17)
                scope = analyze_scopes(parse(source).chunk)
                self.assertFalse([n for n in scope.global_reads
                                  if re.fullmatch(r"[cq][0-9a-f]{32,48}", n)])
                self.assertIn('error("Nerix anti-tamper check failed")', source)

    def test_sample3_preserves_both_branches_and_runtime_behavior(self):
        source = self.results["sample3"].recovered_source
        self.assertIn('print("greater")', source)
        self.assertIn('print("less")', source)
        self.assertIn("else", source)
        logs = []
        runtime = MiniLua()
        runtime.globals.rawset("print", lambda *args: logs.append(args))
        runtime.run_chunk(parse(source).chunk)
        self.assertEqual(logs, [("less",)])

    def test_optimization_remains_available_explicitly(self):
        path = self.ROOT / "v1.1samples" / "sample3.lua"
        result = build_pipeline(settings=EngineSettings(optimize_vm_payload=True)).run(path.read_text())
        self.assertEqual(result.recovered_source.strip(), 'print("less")')


if __name__ == "__main__":
    unittest.main()