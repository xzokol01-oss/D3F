"""Nerix Obfuscator structural detection and build fingerprinting."""

from __future__ import annotations

from dataclasses import dataclass, field
import re
from typing import Any

from core.analysis.scope import analyze_scopes
from core.ast.nodes import (
    AssignStmt,
    BinaryExpr,
    CallExpr,
    CallStmt,
    Chunk,
    DoStmt,
    FunctionBody,
    FunctionExpr,
    IdentifierExpr,
    IfStmt,
    IndexExpr,
    LocalStmt,
    MemberExpr,
    NumberLiteral,
    NumericForStmt,
    ParenExpr,
    ReturnStmt,
    StringLiteral,
    TableConstructorExpr,
    UnaryExpr,
)
from core.pipeline.pass_base import AnalysisPass, PassReport, PipelineContext

_HEADER_VERSION_RE = re.compile(
    r"(NerixLua\s+V[0-9]+(?:\.[0-9]+)*(?:-[A-Za-z0-9]+)?(?:\s+BETA)?|Nerix(?:\s+Obfuscator)?\s+V[0-9]+(?:\.[0-9]+)*(?:-[A-Za-z0-9]+)?(?:\s+BETA)?)",
    re.IGNORECASE,
)


def _eval_int_const(node: Any) -> int | None:
    """Evaluate a pure integer constant expression without mutating AST nodes."""
    if isinstance(node, NumberLiteral) and type(node.value) is int:
        return node.value
    if isinstance(node, ParenExpr):
        return _eval_int_const(node.expr)
    if isinstance(node, UnaryExpr) and node.op == "-":
        v = _eval_int_const(node.operand)
        return (-v) if v is not None else None
    if isinstance(node, BinaryExpr):
        lv = _eval_int_const(node.left)
        rv = _eval_int_const(node.right)
        if lv is not None and rv is not None:
            if node.op == "+":
                return lv + rv
            if node.op == "-":
                return lv - rv
            if node.op == "*":
                return lv * rv
            if node.op == "//" and rv != 0:
                return lv // rv
            if node.op == "%" and rv != 0:
                return lv % rv
    return None


@dataclass(slots=True)
class NerixFingerprintResult:
    """Structured Nerix V1 detection result derived solely from AST & runtime topology."""

    is_nerix_v1: bool
    confidence: str
    handler_table_size: int = 0
    max_string_length: int = 0
    wrapper_style: str = "none"
    nerix_version: str = "unknown"
    loader_compression_detected: bool = False
    intense_vm_detected: bool = False
    verified_signatures: list[str] = field(default_factory=list)
    heuristic_signals: list[str] = field(default_factory=list)


_WALK_FIELDS: dict[type, tuple[str, ...]] = {}


def _walk_nodes(node: Any):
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


def _has_per_proto_compression_loop(chunk: Chunk) -> bool:
    """Detect Nerix per-prototype compressed bytecode loader (`cm <= 3`, `cn * 4` bounds)."""
    for node in _walk_nodes(chunk):
        if not isinstance(node, DoStmt):
            continue
        stmts = node.body.statements
        # Look for prototype table loop (`for i = 1, n do ... end`) verifying `n * 12 ~= #buf` (or 16 for Intense VM)
        has_header_stride = any(
            isinstance(st, IfStmt)
            and any(
                isinstance(sub, BinaryExpr)
                and sub.op == "*"
                and _eval_int_const(sub.right) in (12, 16)
                for sub in _walk_nodes(st.clauses[0].condition)
            )
            for st in stmts[:4]
            if isinstance(st, IfStmt) and st.clauses
        )
        if not has_header_stride:
            continue
        for st in stmts:
            if not isinstance(st, NumericForStmt):
                continue
            has_mul4_lzss = False
            has_mode_check = False
            for sub in _walk_nodes(st.body):
                if (
                    isinstance(sub, BinaryExpr)
                    and sub.op == "*"
                    and _eval_int_const(sub.right) == 4
                ):
                    has_mul4_lzss = True
                elif (
                    isinstance(sub, BinaryExpr)
                    and sub.op in (">", ">=")
                    and _eval_int_const(sub.right) in (2, 3)
                ):
                    has_mode_check = True
            if has_mul4_lzss and has_mode_check:
                return True
    return False


def _has_container_deflate_decoder(chunk: Chunk, sc: Any) -> bool:
    """Detect RFC-1951 DEFLATE Huffman length table + Luau `buffer` container unpacking (V1.0.5+)."""
    if "buffer" not in sc.global_reads:
        return False
    for node in _walk_nodes(chunk):
        if isinstance(node, TableConstructorExpr) and len(node.fields) == 29:
            vals = [_eval_int_const(f.value) for f in node.fields[:8]]
            last = _eval_int_const(node.fields[-1].value)
            if vals == [3, 4, 5, 6, 7, 8, 9, 10] and last == 258:
                return True
    return False


def _detect_intense_vm_features(chunk: Chunk) -> list[str]:
    """Detect confirmed Nerix Intense VM structural hardening signatures from AST."""
    sigs: list[str] = []
    has_16b_lrotate = False
    has_shadow_table_guard = False
    has_step_negation = False

    for node in _walk_nodes(chunk):
        if not has_16b_lrotate and isinstance(node, DoStmt):
            stmts = node.body.statements
            has_mul16 = any(
                isinstance(sub, BinaryExpr)
                and sub.op == "*"
                and _eval_int_const(sub.right) == 16
                for st in stmts[:4]
                if isinstance(st, IfStmt) and st.clauses
                for sub in _walk_nodes(st.clauses[0].condition)
            )
            has_lrot_loop = any(
                isinstance(sub, MemberExpr) and sub.member == "lrotate"
                for st in stmts
                if isinstance(st, NumericForStmt)
                for sub in _walk_nodes(st.body)
            )
            if has_mul16 and has_lrot_loop:
                has_16b_lrotate = True

        elif not has_shadow_table_guard and isinstance(node, FunctionBody) and len(node.params) == 1:
            # Integrity guard checking rolling cursors against parallel shadow arrays
            has_cursor_mod = False
            has_len_cmp = False
            for sub in _walk_nodes(node.body):
                if (
                    isinstance(sub, AssignStmt)
                    and len(sub.targets) == 1
                    and len(sub.values) == 1
                    and isinstance(sub.values[0], BinaryExpr)
                    and sub.values[0].op == "+"
                    and isinstance(sub.values[0].left, BinaryExpr)
                    and sub.values[0].left.op == "%"
                    and isinstance(sub.values[0].left.right, UnaryExpr)
                    and sub.values[0].left.right.op == "#"
                ):
                    has_cursor_mod = True
                elif isinstance(sub, IfStmt) and sub.clauses:
                    cond = sub.clauses[0].condition
                    if isinstance(cond, BinaryExpr) and cond.op == "or":
                        if any(isinstance(u, UnaryExpr) and u.op == "#" for u in _walk_nodes(cond)):
                            has_len_cmp = True
            if has_cursor_mod and has_len_cmp:
                has_shadow_table_guard = True

        elif (
            not has_step_negation
            and isinstance(node, AssignStmt)
            and len(node.targets) == 1
            and len(node.values) == 1
            and isinstance(node.targets[0], IndexExpr)
            and _eval_int_const(node.targets[0].index) is not None
            and isinstance(node.values[0], FunctionExpr)
            and len(node.values[0].body.params) == 2
            and node.values[0].body.body.statements
        ):
            st0 = node.values[0].body.body.statements[0]
            if (
                isinstance(st0, AssignStmt)
                and len(st0.targets) == 1
                and isinstance(st0.targets[0], IdentifierExpr)
                and len(st0.values) == 1
                and isinstance(st0.values[0], BinaryExpr)
                and st0.values[0].op == "-"
                and _eval_int_const(st0.values[0].left) == 0
            ):
                has_step_negation = True

    if has_16b_lrotate:
        sigs.append("intense_vm_16b_lrotate_checksum")
    if has_shadow_table_guard:
        sigs.append("intense_vm_shadow_table_integrity")
    if has_step_negation:
        sigs.append("intense_vm_step_negation")
    return sigs


def detect_nerix_v1(
    chunk: Chunk,
    scope: Any | None = None,
    *,
    source_text: str | None = None,
) -> NerixFingerprintResult:
    """Detect NerixLua V1 obfuscated modules generically from AST signatures."""
    sc = scope or analyze_scopes(chunk)
    verified: list[str] = []
    heuristics: list[str] = []

    nerix_version = "unknown"
    if source_text:
        m_ver = _HEADER_VERSION_RE.search(source_text[:1024])
        if m_ver:
            nerix_version = " ".join(m_ver.group(1).split())

    wrapper_style = "none"
    top_stmts = [s for s in chunk.body.statements if type(s).__name__ != "EmptyStmt"]
    if top_stmts:
        last = top_stmts[-1]
        if isinstance(last, ReturnStmt) and len(last.values) == 1 and isinstance(last.values[0], CallExpr):
            if isinstance(last.values[0].callee, FunctionExpr):
                wrapper_style = "return_iife"
                verified.append("top_level_return_iife")
            else:
                wrapper_style = "return_call"
                verified.append("top_level_return_call")
        elif isinstance(last, CallStmt) and isinstance(last.call, CallExpr):
            if isinstance(last.call.callee, FunctionExpr):
                wrapper_style = "call_iife"
                verified.append("top_level_call_iife")
            else:
                wrapper_style = "call_wrapper"
                verified.append("top_level_call_wrapper")

    handler_counts_by_tbl: dict[str, int] = {}
    factory_call_counts_by_tbl: dict[str, int] = {}
    factory_2arg_fn_count = 0
    factory_3arg_fn_count = 0
    max_string_len = 0
    step_arity = 0
    for node in _walk_nodes(chunk):
        if isinstance(node, StringLiteral) and len(node.raw_bytes) > max_string_len:
            max_string_len = len(node.raw_bytes)
        elif isinstance(node, FunctionBody):
            if len(node.params) == 1 and len(node.body.statements) == 1:
                st0 = node.body.statements[0]
                if (
                    isinstance(st0, ReturnStmt)
                    and len(st0.values) == 1
                    and isinstance(st0.values[0], FunctionExpr)
                ):
                    n_inner = len(st0.values[0].body.params)
                    if n_inner == 2:
                        factory_2arg_fn_count += 1
                    elif n_inner == 3:
                        factory_3arg_fn_count += 1
            elif len(node.params) in (4, 5):
                # Recognize either 5-arg dispatch step trampoline or 4/5-arg __call trampoline
                st_cnt = len(node.body.statements)
                if 2 <= st_cnt <= 24:
                    # 5-arg: `t = ...; h = t[k + 1] ...; return h(f, p)`
                    # 4-arg: `t = f.__1[...]; h = t[k + 1] ...; return h(f, p)`
                    # V1.0.9: `h = dmap[insn[op] + 1]; return h[hk](f, ki, insn)`
                    has_call_dispatch = any(
                        isinstance(sub, ReturnStmt)
                        and len(sub.values) == 1
                        and isinstance(sub.values[0], CallExpr)
                        and isinstance(sub.values[0].callee, (IdentifierExpr, IndexExpr))
                        and len(sub.values[0].args) in (2, 3)
                        for sub in _walk_nodes(node.body)
                    )
                    if has_call_dispatch and len(node.params) > step_arity:
                        step_arity = len(node.params)
        elif isinstance(node, AssignStmt) and len(node.targets) == 1 and len(node.values) == 1:
            t = node.targets[0]
            v = node.values[0]
            if isinstance(t, IndexExpr) and _eval_int_const(t.index) is not None:
                tname = getattr(t.base, "name", "") or "__anon"
                if isinstance(v, FunctionExpr) and len(v.body.params) == 2:
                    handler_counts_by_tbl[tname] = handler_counts_by_tbl.get(tname, 0) + 1
                elif isinstance(v, CallExpr) and len(v.args) == 1 and isinstance(v.args[0], IdentifierExpr):
                    factory_call_counts_by_tbl[tname] = factory_call_counts_by_tbl.get(tname, 0) + 1

    factory_fn_count = factory_3arg_fn_count if factory_3arg_fn_count >= 25 else factory_2arg_fn_count
    has_step_fn = step_arity in (4, 5)
    max_direct_handlers = max(handler_counts_by_tbl.values(), default=0)
    max_factory_calls = max(factory_call_counts_by_tbl.values(), default=0) if factory_fn_count >= 25 else 0
    used_factory_handlers = max_factory_calls > max_direct_handlers
    max_handlers = max(max_direct_handlers, max_factory_calls)
    loader_compression = _has_per_proto_compression_loop(chunk) if max_handlers >= 25 else False
    container_deflate = _has_container_deflate_decoder(chunk, sc)
    has_nrx_payload = container_deflate and any(
        isinstance(n, StringLiteral) and n.raw_bytes.startswith(b"NRX | ")
        for n in _walk_nodes(chunk)
    )
    has_deflate_loadstring_shell = (
        container_deflate
        and (has_nrx_payload or any(
            isinstance(n, CallExpr) and isinstance(n.callee, MemberExpr)
            and n.callee.member == "concat" and any(
                isinstance(a, TableConstructorExpr) and sum(
                    len(f.value.raw_bytes) for f in a.fields if isinstance(f.value, StringLiteral)
                ) >= 180 for a in n.args
            ) for n in _walk_nodes(chunk)
        ))
        and wrapper_style != "none"
        and ("loadstring" in sc.global_reads or "load" in sc.global_reads)
    )
    if has_deflate_loadstring_shell:
        loader_compression = True
    intense_sigs = _detect_intense_vm_features(chunk) if max_handlers >= 25 else []
    intense_vm = bool(intense_sigs)
    if max_handlers >= 25:
        verified.append(f"vm_handler_table(size>={max_handlers})")
    if used_factory_handlers:
        verified.append(f"vm_factory_handler_table(factories>={factory_fn_count})")
    if factory_3arg_fn_count >= 25:
        verified.append("v1_0_9_bitpack_vm")
    if max_string_len >= 180:
        verified.append(f"encoded_bytecode_payload(len={max_string_len})")
    if has_step_fn:
        verified.append(f"vm_{step_arity}arg_step_trampoline")
        if step_arity == 4:
            verified.append("4arg_compact_call_trampoline")
    if loader_compression and not has_deflate_loadstring_shell:
        verified.append("per_proto_lz77_bytecode_compression")
    if container_deflate:
        verified.append("container_deflate_buffer_decoder")
    if has_deflate_loadstring_shell:
        verified.append("compressed_loadstring_outer_wrapper")
    verified.extend(intense_sigs)

    has_bit32 = any(g in sc.global_reads for g in ("bit32", "bit"))
    has_string_ops = "string" in sc.global_reads or any(
        r in sc.global_reads for r in ("loadstring", "load", "setmetatable")
    )
    if has_bit32:
        heuristics.append("bitwise_primitives")
    if has_string_ops:
        heuristics.append("vm_runtime_helpers")

    is_nerix = (
        (max_handlers >= 25 and (max_string_len >= 180 or has_step_fn) and wrapper_style != "none")
        or has_deflate_loadstring_shell
    )
    if not is_nerix and max_handlers >= 60 and max_string_len >= 100:
        is_nerix = True

    if is_nerix and nerix_version == "unknown":
        nerix_version = "NerixLua V1"

    confidence = "high" if (is_nerix and ((max_handlers >= 60 and max_string_len >= 180) or has_deflate_loadstring_shell)) else (
        "medium" if is_nerix else ("low" if heuristics else "unclassified")
    )

    return NerixFingerprintResult(
        is_nerix_v1=is_nerix,
        confidence=confidence,
        handler_table_size=max_handlers,
        max_string_length=max_string_len,
        wrapper_style=wrapper_style,
        nerix_version=nerix_version,
        loader_compression_detected=loader_compression,
        intense_vm_detected=intense_vm,
        verified_signatures=verified,
        heuristic_signals=heuristics,
    )


class NerixFingerprintPass(AnalysisPass):
    """Identifies Nerix structural patterns and build configuration markers."""

    name = "nerix_fingerprint"
    depends_on = ("structural_detection",)

    def run(self, ctx: PipelineContext, options: dict[str, Any]) -> PassReport:
        scope = ctx.scope or analyze_scopes(ctx.chunk)
        ctx.scope = scope
        det = ctx.detection

        res = detect_nerix_v1(ctx.chunk, scope, source_text=ctx.original_source)
        heuristic_signals = list(res.heuristic_signals)
        if det is not None:
            for item in det.heuristic_indicators:
                if item not in heuristic_signals:
                    heuristic_signals.append(item)

        vm_related_globals = sorted(
            g
            for g in scope.global_reads
            if g in {"load", "loadstring", "getfenv", "setfenv", "bit32", "debug"}
        )
        if vm_related_globals:
            tag = f"vm_or_env_globals ({', '.join(vm_related_globals)})"
            if tag not in heuristic_signals:
                heuristic_signals.append(tag)

        vm_comp_status = "unknown"
        intense_vm_status = "unknown"
        if res.is_nerix_v1:
            if "compressed_loadstring_outer_wrapper" in res.verified_signatures:
                vm_comp_status = "verified_supported_deflate_loadstring"
            elif res.loader_compression_detected:
                vm_comp_status = "verified_supported_per_proto_lz77"
            else:
                vm_comp_status = "off_verified_supported"
            intense_vm_status = (
                "enabled_verified_supported"
                if res.intense_vm_detected
                else "off_verified_supported"
            )

        node_channel = "Beta" if ("BETA" in res.nerix_version.upper() or "1.0.5" in res.nerix_version) else "Main"

        fingerprint = {
            "is_nerix_confirmed": res.is_nerix_v1,
            "confidence": res.confidence,
            "family": "NerixLua V1" if res.is_nerix_v1 else "unknown",
            "nerix_version": res.nerix_version if res.is_nerix_v1 else "unknown",
            "node_channel": node_channel if res.is_nerix_v1 else "unknown",
            "vm_compression": vm_comp_status,
            "loader_compression_detected": res.loader_compression_detected,
            "intense_vm": intense_vm_status,
            "intense_vm_detected": res.intense_vm_detected,
            "handler_table_size": res.handler_table_size,
            "max_string_length": res.max_string_length,
            "wrapper_style": res.wrapper_style,
            "verified_signatures": res.verified_signatures,
            "heuristic_signals": heuristic_signals,
        }
        ctx.nerix_fingerprint = fingerprint

        unresolved: list[str] = []
        if not res.is_nerix_v1:
            unresolved.append(
                "No Nerix V1 VM signature detected; standard static passes only"
            )

        return PassReport(
            pass_name=self.name,
            executed=True,
            detected=res.verified_signatures or heuristic_signals,
            changed=[],
            change_count=0,
            unresolved=unresolved,
            verified=True,
            metadata=fingerprint,
        )
