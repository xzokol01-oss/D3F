"""End-to-end tests for pipeline configurability and CLI options."""

from __future__ import annotations

import json
import io
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from config.pipeline_config import default_pipeline_config
from config.settings import EngineSettings
from deobfuscation.passes import build_pipeline
from core.pipeline.pass_base import PassReport
import main as cli


class TestPipelineAndCLI(unittest.TestCase):
    ROOT = Path(__file__).resolve().parent.parent

    def test_pipeline_progress_matches_collected_timings(self) -> None:
        events = []
        result = build_pipeline(settings=EngineSettings(collect_timing=True)).run(
            "local x = 1 + 2\nprint(x)\n",
            progress=lambda label, duration: events.append((label, duration)),
        )
        self.assertEqual(events[0][0], "lexer")
        self.assertEqual(events[1][0], "parser")
        self.assertTrue(any("changes" in label for label, _ in events))
        self.assertTrue(all(duration >= 0 for _, duration in events))
        self.assertIn("validate_output", result.stage_timings)
        self.assertTrue(result.syntax_valid)

    def test_cli_flow_is_stderr_only_and_can_be_hidden(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / "input.lua"
            source.write_text('print("hello")\n', encoding="utf-8")
            outputs = []
            for flags in ([], ["--quiet"]):
                stdout, stderr = io.StringIO(), io.StringIO()
                with redirect_stdout(stdout), redirect_stderr(stderr):
                    code = cli.main([str(source), *flags])
                self.assertEqual(code, 0, stderr.getvalue())
                self.assertNotIn("[nerix]", stdout.getvalue())
                if flags:
                    self.assertEqual(stderr.getvalue(), "")
                else:
                    self.assertIn("Deobfuscating", stderr.getvalue())
                    self.assertIn("pass:nerix_devirtualize", stderr.getvalue())
                    self.assertIn("Done in", stderr.getvalue())
                    self.assertIn("output syntax verified", stderr.getvalue())
                outputs.append(stdout.getvalue())
            self.assertEqual(outputs[0], outputs[1])

    def test_cli_failed_vm_does_not_write_partial_output(self) -> None:
        for metadata, unresolved in (
            ({"error": "sealed constants remain locked"}, []),
            ({"unknown_handlers": [7]}, ["Unclassified VM handler H7"]),
        ):
            with self.subTest(metadata=metadata), tempfile.TemporaryDirectory() as tmp:
                output = Path(tmp) / "partial.lua"
                extracted = Path(tmp) / "anti.lua"
                result = SimpleNamespace(pass_reports=[PassReport(
                    pass_name="nerix_devirtualize", verified=False,
                    metadata=metadata, unresolved=unresolved,
                )])
                stderr, stdout = io.StringIO(), io.StringIO()
                with patch.object(cli, "build_pipeline") as build, redirect_stderr(stderr), redirect_stdout(stdout):
                    build.return_value.run.return_value = result
                    code = cli.main([
                        str(self.ROOT / "fixtures" / "n001_baseline_input.lua"),
                        "-o", str(output), "--extract-anti-tamper", str(extracted),
                    ])
                self.assertEqual(code, 1)
                self.assertIn("Deobfuscation failed:", stderr.getvalue())
                self.assertNotIn("no Nerix embedded", stderr.getvalue())
                self.assertFalse(output.exists())
                self.assertFalse(extracted.exists())
                self.assertEqual(stdout.getvalue(), "")

    def test_pipeline_preserves_input_and_supports_disable(self) -> None:
        src = "local x = 1 + 2\nprint(x)\n"
        cfg = default_pipeline_config(disabled_passes={"constant_folding"})
        res = build_pipeline(settings=EngineSettings(), config=cfg).run(src)
        self.assertEqual(res.original_source, src)
        self.assertIn("1 + 2", res.recovered_source)
        self.assertTrue(res.syntax_valid)

    def test_cli_output_report_ast_ir(self) -> None:
        fixture = self.ROOT / "fixtures" / "static_obfuscation_patterns.lua"
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            out_lua = tmp / "out.lua"
            rep_json = tmp / "report.json"
            ast_json = tmp / "ast.json"
            ir_json = tmp / "ir.json"

            proc = subprocess.run(
                [
                    sys.executable,
                    str(self.ROOT / "main.py"),
                    str(fixture),
                    "-o",
                    str(out_lua),
                    "--rename",
                    "--report-json",
                    str(rep_json),
                    "--ast-json",
                    str(ast_json),
                    "--ir-json",
                    str(ir_json),
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assertEqual(out_lua.read_text(encoding="utf-8").strip(), 'print("Hello, World", 35, "beta")')

            report = json.loads(rep_json.read_text(encoding="utf-8"))
            self.assertTrue(report["syntax_valid"])
            self.assertFalse(report["nerix_fingerprint"]["is_nerix_confirmed"])

            ast_data = json.loads(ast_json.read_text(encoding="utf-8"))
            self.assertEqual(ast_data["type"], "Chunk")

            ir_data = json.loads(ir_json.read_text(encoding="utf-8"))
            self.assertGreaterEqual(len(ir_data["functions"]), 1)

    def test_cli_validate_only_and_list_passes(self) -> None:
        proc_list = subprocess.run(
            [sys.executable, str(self.ROOT / "main.py"), "--list-passes"],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(proc_list.returncode, 0)
        self.assertIn("constant_folding", proc_list.stdout)

        proc_val = subprocess.run(
            [
                sys.executable,
                str(self.ROOT / "main.py"),
                str(self.ROOT / "fixtures" / "n001_baseline_input.lua"),
                "--validate-only",
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(proc_val.returncode, 0)
        self.assertIn("OK:", proc_val.stdout)

    def test_cli_keep_and_extract_anti_tamper(self) -> None:
        sample = self.ROOT / "samples" / "N001.lua"
        expected = self.ROOT / "expected" / "N001.lua"
        if not sample.is_file():
            self.skipTest("samples/N001.lua not present")

        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            out_lua = tmp / "out.lua"
            at_lua = tmp / "extracted_at.lua"
            kept_lua = tmp / "kept.lua"
            rep_json = tmp / "report.json"

            # 1) Normal recovery + separate anti-tamper extraction + report JSON
            proc_ext = subprocess.run(
                [
                    sys.executable,
                    str(self.ROOT / "main.py"),
                    str(sample),
                    "--rename",
                    "-o",
                    str(out_lua),
                    "--extract-anti-tamper",
                    str(at_lua),
                    "--report-json",
                    str(rep_json),
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(proc_ext.returncode, 0, proc_ext.stderr)
            self.assertEqual(out_lua.read_text(encoding="utf-8"), expected.read_text(encoding="utf-8"))
            at_text = at_lua.read_text(encoding="utf-8")
            self.assertIn("NerixLua V1.0-rc22", at_text)
            self.assertIn("VM fault U5Z5LENZ7Y", at_text)
            self.assertNotIn("NerixMatrix", at_text)

            rep = json.loads(rep_json.read_text(encoding="utf-8"))
            self.assertTrue(rep["anti_tamper"]["detected"])
            self.assertIn("vm_selftest_suite", rep["anti_tamper"]["layers"])
            self.assertEqual(len(rep["anti_tamper"]["check_modules"]), 21)

            # 2) --keep-anti-tamper preserves both anti-tamper and user code
            proc_keep = subprocess.run(
                [
                    sys.executable,
                    str(self.ROOT / "main.py"),
                    str(sample),
                    "--rename",
                    "--keep-anti-tamper",
                    "-o",
                    str(kept_lua),
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(proc_keep.returncode, 0, proc_keep.stderr)
            kept_text = kept_lua.read_text(encoding="utf-8")
            self.assertIn("VM fault U5Z5LENZ7Y", kept_text)
            self.assertIn("NerixMatrix", kept_text)

            # 3) Extracting anti-tamper from a non-Nerix file exits cleanly with diagnostic
            proc_non_nerix = subprocess.run(
                [
                    sys.executable,
                    str(self.ROOT / "main.py"),
                    str(self.ROOT / "fixtures" / "static_obfuscation_patterns.lua"),
                    "--extract-anti-tamper",
                    str(tmp / "missing.lua"),
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(proc_non_nerix.returncode, 1)
            self.assertIn("no Nerix embedded anti-tamper suite detected", proc_non_nerix.stderr)
            self.assertFalse((tmp / "missing.lua").exists())


if __name__ == "__main__":
    unittest.main()
