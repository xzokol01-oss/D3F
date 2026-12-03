"""Pipeline pass wrapper for NerixLua V1 VM devirtualization."""

from __future__ import annotations

from collections import Counter
from typing import Any

from core.analysis.scope import analyze_scopes
from core.pipeline.pass_base import AnalysisPass, PassReport, PipelineContext
from deobfuscation.nerix.anti_tamper import (
    analyze_nerix_anti_tamper,
    simplify_and_format_anti_tamper,
)
from deobfuscation.nerix.extractor import extract_nerix_vm
from deobfuscation.nerix.fingerprint import detect_nerix_v1
from deobfuscation.nerix.lifter import lift_nerix_vm_parts


class NerixDevirtualizePass(AnalysisPass):
    """Unpacks, decodes, classifies, and lifts NerixLua V1 VM modules into plain Lua AST."""

    name = "nerix_devirtualize"
    depends_on = ("nerix_fingerprint",)

    def run(self, ctx: PipelineContext, options: dict[str, Any]) -> PassReport:
        fp = ctx.nerix_fingerprint
        if fp:
            is_nerix = bool(fp.get("is_nerix_confirmed"))
        else:
            res = detect_nerix_v1(ctx.chunk, ctx.scope)
            is_nerix = res.is_nerix_v1

        if not is_nerix:
            return PassReport(
                pass_name=self.name,
                executed=True,
                detected=[],
                changed=[],
                change_count=0,
                unresolved=[],
                verified=True,
                metadata={"skipped": True, "reason": "not_nerix_v1"},
            )

        strip_selftest = bool(options.get("strip_selftest", not ctx.settings.keep_anti_tamper))
        strip_decoys = bool(options.get("strip_decoys", True))
        extract_at = bool(options.get("extract_anti_tamper", ctx.settings.extract_anti_tamper))

        max_steps = getattr(ctx.settings, "max_minilua_steps", 60_000_000)
        try:
            vm = extract_nerix_vm(ctx.chunk, max_steps=max_steps)
            lifted_chunk, anti_tamper_chunk, at_stmts, lift_meta = lift_nerix_vm_parts(
                vm,
                strip_selftest=strip_selftest,
                strip_decoys=strip_decoys,
                extract_anti_tamper=extract_at,
            )
        except Exception as exc:
            return PassReport(
                pass_name=self.name,
                executed=True,
                detected=["nerix_v1_detected"],
                changed=[],
                change_count=0,
                unresolved=[f"Nerix devirtualization error: {exc}"],
                verified=False,
                metadata={"skipped": False, "error": str(exc)},
            )

        ctx.chunk = lifted_chunk
        ctx.scope = analyze_scopes(ctx.chunk)

        if vm.inner_chunk is not None and ctx.nerix_fingerprint is not None:
            inner_fp = detect_nerix_v1(vm.inner_chunk, source_text=vm.inner_source)
            fp_dict = ctx.nerix_fingerprint
            if inner_fp.handler_table_size:
                fp_dict["handler_table_size"] = inner_fp.handler_table_size
            merged_sigs = list(fp_dict.get("verified_signatures", []))
            for sig in inner_fp.verified_signatures:
                if sig not in merged_sigs:
                    merged_sigs.append(sig)
            fp_dict["verified_signatures"] = merged_sigs
            if inner_fp.intense_vm_detected:
                fp_dict["intense_vm_detected"] = True
                fp_dict["intense_vm"] = "enabled_verified_supported"
            if (
                "compressed_loadstring_outer_wrapper" in merged_sigs
                and "per_proto_lz77_bytecode_compression" in merged_sigs
            ):
                fp_dict["vm_compression"] = "verified_supported_deflate_loadstring_and_per_proto_lz77"

        at_summary = analyze_nerix_anti_tamper(vm, ctx.nerix_fingerprint, at_stmts)
        ctx.anti_tamper_summary = at_summary.to_dict()
        if extract_at and anti_tamper_chunk is not None:
            ctx.anti_tamper_source = simplify_and_format_anti_tamper(
                anti_tamper_chunk,
                at_summary,
                ctx.settings,
            )

        mode_counts = Counter(h.mode for h in vm.handlers.values())
        unknown_handlers = sorted(hid for hid, h in vm.handlers.items() if h.mode == "UNKNOWN")
        insns_total = sum(len(p.insns) for p in vm.protos)

        detected = [
            f"protos_decoded={len(vm.protos)}",
            f"insns_decoded={insns_total}",
            f"handlers_classified={len(vm.handlers) - len(unknown_handlers)}/{len(vm.handlers)}",
        ]
        if at_summary.detected:
            detected.append(f"anti_tamper_layers={','.join(at_summary.layers)}")
        changed = [
            f"Devirtualized {len(vm.protos)} Nerix VM prototypes ({insns_total} instructions, {lift_meta.get('closures_lifted', 0)} closures lifted)"
        ]
        for note in lift_meta.get("notes", []):
            changed.append(f"Lifter cleanup: {note}")
        if not strip_selftest and at_summary.selftest_statement_count:
            changed.append("Preserved Nerix self-test anti-tamper preamble (--keep-anti-tamper)")
        if extract_at and ctx.anti_tamper_source:
            changed.append("Extracted standalone Nerix anti-tamper Lua module")
        dead_removed = int(lift_meta.get("dead_pure_trees_removed", 0))
        if dead_removed:
            changed.append(f"Eliminated {dead_removed} dead pure decoy/temp statement(s)")

        unresolved = [f"Unclassified VM handler H{hid}" for hid in unknown_handlers]

        return PassReport(
            pass_name=self.name,
            executed=True,
            detected=detected,
            changed=changed,
            change_count=max(1, insns_total),
            unresolved=unresolved,
            verified=(len(unknown_handlers) == 0),
            metadata={
                "skipped": False,
                "protos_total": len(vm.protos),
                "insns_total": insns_total,
                "handler_modes": dict(mode_counts),
                "unknown_handlers": unknown_handlers,
                "lift_meta": lift_meta,
                "anti_tamper": ctx.anti_tamper_summary,
            },
        )
