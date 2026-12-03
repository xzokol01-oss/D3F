"""NerixLua V1 anti-tamper detection, structural analysis, and extraction."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
import re
from typing import Any

from core.analysis.scope import analyze_scopes
from core.ast.nodes import (
    AssignStmt,
    Block,
    CallExpr,
    CallStmt,
    Chunk,
    IdentifierExpr,
    IfClause,
    IfStmt,
    LocalStmt,
    MemberExpr,
    Statement,
    StringLiteral,
    TableConstructorExpr,
    clone_ast,
)
from core.lexer.lexer import LexResult
from core.pipeline.pass_base import PipelineContext
from config.settings import EngineSettings
from deobfuscation.constants.folder import ConstantFoldingPass
from deobfuscation.controlflow.analyzer import ControlFlowAnalysisPass
from deobfuscation.expressions.simplifier import ExpressionSimplificationPass
from deobfuscation.strings.decoder import StringRecoveryPass
from deobfuscation.variables.analyzer import VariableAnalysisPass
from formatter.generator import generate_source

_KNOWN_SELFTEST_MARKERS = (
    "Nerix Obfuscator",
    "failureText",
    "__NRXNONCE__",
    "NrxProbeChild",
    "extra-libraries",
    "traceback-shape",
    "ray-geometry",
    "terrain-geometry",
)

_NONCE_RE = re.compile(r"^[A-Z0-9]{12}$")


def _walk_nodes(node: Any):
    yield node
    if isinstance(node, list):
        for item in node:
            yield from _walk_nodes(item)
    elif hasattr(node, "__dataclass_fields__"):
        for fname in node.__dataclass_fields__:
            if fname == "span":
                continue
            val = getattr(node, fname)
            if val is not None:
                yield from _walk_nodes(val)


def _contains_text(node: Any, needle: str) -> bool:
    for sub in _walk_nodes(node):
        if isinstance(sub, StringLiteral):
            t = sub.as_utf8_text()
            if t is not None and needle in t:
                return True
    return False


def _collect_all_id_names(node: Any) -> set[str]:
    names: set[str] = set()
    for sub in _walk_nodes(node):
        if isinstance(sub, IdentifierExpr):
            names.add(sub.name)
    return names


def _collect_top_free_reads(stmts: list[Statement]) -> set[str]:
    """Collect identifier names referenced as reads across `stmts` (conservative scope check)."""
    # Import locally to avoid circular import between lifter and anti_tamper.
    from deobfuscation.nerix.lifter import _collect_free_reads

    return _collect_free_reads(stmts)


def _is_vm_fault_error_stmt(bs: Statement) -> bool:
    if not (isinstance(bs, CallStmt) and isinstance(bs.call, CallExpr)):
        return False
    callee = bs.call.callee
    is_err = (
        (isinstance(callee, IdentifierExpr) and callee.name == "error")
        or (isinstance(callee, MemberExpr) and callee.member == "error")
    )
    return is_err and _contains_text(bs, "VM fault ")


def find_nerix_selftest_boundary(stmts: list[Statement]) -> int:
    """Return statement index of the final Nerix self-test fault guard, or -1 if absent."""
    # V1.1 seals constants behind two bootstrap callbacks rather than a
    # literal VM-fault error. Require the suite AND the complete handshake;
    # never treat an arbitrary error guard as removable user code.
    import re

    def callback(st: Statement, arity: int) -> bool:
        return (
            isinstance(st, CallStmt)
            and isinstance(st.call, CallExpr)
            and isinstance(st.call.callee, IdentifierExpr)
            and re.fullmatch(r"q[0-9a-f]{48}", st.call.callee.name) is not None
            and len(st.call.args) == arity
        )

    has_sealed_suite = False
    for i, st in enumerate(stmts):
        if isinstance(st, LocalStmt) and any(
            isinstance(sub, MemberExpr) and sub.member == "_pauseCheck"
            for sub in _walk_nodes(st)
        ):
            has_sealed_suite = True
        if (has_sealed_suite and i > 0 and callback(st, 0)
                and callback(stmts[i - 1], 2)):
            return i
    for i, st in enumerate(stmts[:30]):
        if not (isinstance(st, IfStmt) and st.clauses):
            continue
        all_fault_clauses = all(
            any(_is_vm_fault_error_stmt(bs) for bs in cl.body.statements)
            for cl in st.clauses
        )
        if not (all_fault_clauses and (len(st.clauses) == 1 or st.else_body is not None)):
            continue
        has_suite = any(
            any(_contains_text(prev, marker) for marker in _KNOWN_SELFTEST_MARKERS)
            or (_contains_text(prev, "FI") and _contains_text(prev, "Fd"))
            for prev in stmts[:i]
        )
        if has_suite:
            return i
    return -1


def strip_nerix_selftest_stmts(stmts: list[Statement]) -> tuple[list[Statement], list[str]]:
    """Strip Nerix's embedded self-test preamble and return `(user_stmts, notes)`."""
    from deobfuscation.nerix.lifter import _collect_free_reads

    out = list(stmts)
    selftest_end_idx = find_nerix_selftest_boundary(out)
    if selftest_end_idx < 0:
        return out, []

    has_leading_hoist = bool(out and isinstance(out[0], LocalStmt) and not out[0].values)
    selftest_slice = out[1 if has_leading_hoist else 0 : selftest_end_idx + 1]

    selftest_assigned: set[str] = set()
    for prev in selftest_slice:
        if isinstance(prev, LocalStmt):
            for ln in prev.names:
                selftest_assigned.add(ln.name)
        elif isinstance(prev, AssignStmt):
            for tgt in prev.targets:
                if isinstance(tgt, IdentifierExpr):
                    selftest_assigned.add(tgt.name)

    end_if = out[selftest_end_idx]
    tail: list[Statement] = []
    if isinstance(end_if, IfStmt) and end_if.else_body is not None:
        tail.extend(end_if.else_body.statements)
    tail.extend(out[selftest_end_idx + 1 :])

    # Drop trailing bare `return` generated when lifting an else-wrapped module chunk.
    from core.ast.nodes import ReturnStmt

    while tail and isinstance(tail[-1], ReturnStmt) and not tail[-1].values:
        tail.pop()

    later_reads = _collect_free_reads(tail)
    if selftest_assigned & later_reads:
        return out, []

    if has_leading_hoist:
        later_free = _collect_free_reads(tail, include_target_writes=True)
        surviving = [ln for ln in out[0].names if ln.name in later_free]  # type: ignore[attr-defined]
        if surviving:
            out = [LocalStmt(names=surviving, values=[])] + tail
        else:
            out = tail
    else:
        out = tail

    return out, ["stripped_nerix_selftest_preamble"]


def extract_nerix_anti_tamper_stmts(stmts: list[Statement]) -> list[Statement]:
    """Isolate Nerix's embedded anti-tamper self-test statements without user payload code."""
    end_idx = find_nerix_selftest_boundary(stmts)
    if end_idx < 0:
        return []

    at_stmts = [clone_ast(st) for st in stmts[: end_idx + 1]]
    end_if = at_stmts[-1]
    if isinstance(end_if, IfStmt) and end_if.else_body is not None:
        end_if = IfStmt(
            clauses=[IfClause(condition=cl.condition, body=cl.body) for cl in end_if.clauses],
            else_body=None,
        )
        at_stmts[-1] = end_if

    # Trim leading hoisted user-only local declarations (e.g. `local v7, v8, ...`).
    if at_stmts and isinstance(at_stmts[0], LocalStmt) and not at_stmts[0].values:
        used_in_at = _collect_all_id_names(at_stmts[1:])
        kept = [ln for ln in at_stmts[0].names if ln.name in used_in_at]
        if kept:
            at_stmts[0] = LocalStmt(names=kept, values=[])
        else:
            at_stmts.pop(0)

    return at_stmts


def detach_sealed_vm_callbacks(stmts: list[Statement]) -> list[Statement]:
    """Detach VM-only unlock calls from an already isolated sealed self-test.

    The unlock pair operates on the original decoder's captured state, not the
    self-test. A standalone suite must not call those missing bootstrap globals.
    Keep the checks and replace their shared bootstrap failure thunk with error.
    """
    if len(stmts) < 4 or find_nerix_selftest_boundary(stmts) != len(stmts) - 1:
        return stmts
    last = stmts[-1]
    if not (isinstance(last, CallStmt) and isinstance(last.call, CallExpr)
            and not last.call.args):
        return stmts  # Older suites terminate in a literal VM-fault guard.

    out = [clone_ast(st) for st in stmts[:-2]]
    guards = out[-2:]
    calls = []
    for guard in guards:
        if not (isinstance(guard, IfStmt) and len(guard.clauses) == 1
                and guard.else_body is None):
            return stmts
        body = guard.clauses[0].body.statements
        if not (len(body) == 1 and isinstance(body[0], CallStmt)
                and isinstance(body[0].call, CallExpr)
                and isinstance(body[0].call.callee, IdentifierExpr)
                and not body[0].call.args):
            return stmts
        calls.append(body[0].call)
    name = calls[0].callee.name
    scope = analyze_scopes(Chunk(body=Block(statements=out)))
    if (calls[1].callee.name != name or scope.global_reads.get(name) != 2
            or any(not scope.is_global_unshadowed(call.callee) for call in calls)):
        return stmts
    for call in calls:
        call.callee = IdentifierExpr(name="error")
        call.args = [StringLiteral(raw_bytes=b"Nerix anti-tamper check failed")]
    return out


@dataclass(slots=True)
class AntiTamperSummary:
    """Structured inventory of Nerix obfuscator anti-tamper mechanisms."""

    detected: bool = False
    obfuscator_version: str | None = None
    layers: list[str] = field(default_factory=list)
    failure_text: str | None = None
    nonce: str | None = None
    check_modules: list[str] = field(default_factory=list)
    selftest_statement_count: int = 0
    has_error_trap: bool = False
    outer_guards: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _extract_check_modules(stmts: list[Statement]) -> list[str]:
    for node in _walk_nodes(stmts):
        if not isinstance(node, TableConstructorExpr) or len(node.fields) < 10:
            continue
        names: list[str] = []
        ok = True
        for fld in node.fields:
            sub = fld.value
            if (
                fld.key is None
                and isinstance(sub, TableConstructorExpr)
                and len(sub.fields) in (2, 3)
                and sub.fields[0].key is None
                and isinstance(sub.fields[0].value, StringLiteral)
            ):
                txt = sub.fields[0].value.as_utf8_text()
                if txt is None:
                    ok = False
                    break
                names.append(txt)
            else:
                ok = False
                break
        if ok and "nonce" in names and "executor" in names:
            return names
    return []


def _extract_nonce_and_meta(stmts: list[Statement]) -> tuple[str | None, str | None, str | None, bool]:
    nonce: str | None = None
    failure_text: str | None = None
    selftest_version: str | None = None
    has_error_trap = False

    for node in _walk_nodes(stmts):
        if isinstance(node, StringLiteral):
            txt = node.as_utf8_text()
            if txt is None:
                continue
            if selftest_version is None and "Nerix Obfuscator" in txt:
                selftest_version = txt
            if failure_text is None and txt.startswith("VM fault "):
                failure_text = txt
            if nonce is None and _NONCE_RE.match(txt) and not txt.startswith("VM"):
                nonce = txt
        elif isinstance(node, CallExpr) and len(node.args) >= 2:
            if isinstance(node.args[1], StringLiteral) and node.args[1].as_utf8_text() == "":
                callee_txt = ""
                if isinstance(node.callee, IdentifierExpr):
                    callee_txt = node.callee.name
                elif isinstance(node.callee, MemberExpr):
                    callee_txt = node.callee.member
                if "pcall" in callee_txt or isinstance(node.args[0], (IdentifierExpr, MemberExpr)):
                    has_error_trap = True

    return nonce, failure_text, selftest_version, has_error_trap


def analyze_nerix_anti_tamper(
    vm_data: Any,
    fp_dict: dict[str, Any] | None,
    selftest_stmts: list[Statement],
) -> AntiTamperSummary:
    """Inspect decoded Nerix VM metadata and lifted preamble statements for anti-tamper layers."""
    fp = fp_dict or {}
    sigs = set(fp.get("verified_signatures", []))

    layers: list[str] = []
    outer_guards: dict[str, Any] = {}

    if "compressed_loadstring_outer_wrapper" in sigs:
        layers.append("outer_container_checksum")
        outer_guards["outer_container_checksum"] = (
            "Base90 + LCG XOR/sub stream (48271 % 2147483647) + dual 32-bit rolling checksums + RFC-1951 DEFLATE length verification"
        )

    if fp.get("intense_vm_detected") or "intense_vm_16b_lrotate_checksum" in sigs:
        layers.append("intense_vm_integrity")
        outer_guards["intense_vm_integrity"] = (
            "16-byte per-proto header bit32.lrotate rolling checksum + shadow-table/global anti-hook verifier + bit32.bxor index token guard"
        )

    has_decrypt_tail = any(
        getattr(ins.spec, "kind", None) == "DECRYPT_TAIL"
        for proto in getattr(vm_data, "protos", [])
        for ins in getattr(proto, "insns", [])
    )
    if has_decrypt_tail:
        layers.append("decrypt_tail_gate")
        outer_guards["decrypt_tail_gate"] = (
            "Deferred instruction stream decryption (`DECRYPT_TAIL`) gated behind VM self-test preamble"
        )

    nonce: str | None = None
    failure_text: str | None = None
    selftest_version: str | None = None
    has_error_trap = False
    check_modules: list[str] = []

    if selftest_stmts:
        layers.append("vm_selftest_suite")
        nonce, failure_text, selftest_version, has_error_trap = _extract_nonce_and_meta(selftest_stmts)
        check_modules = _extract_check_modules(selftest_stmts)
        if has_error_trap:
            layers.append("error_trap_check")

    version_hint = fp.get("nerix_version")
    if selftest_version and "V1.0-rc22" in selftest_version:
        obf_ver = "NerixLua V1.0-rc22"
    elif version_hint and version_hint != "unknown":
        obf_ver = str(version_hint)
    elif selftest_version:
        obf_ver = selftest_version
    elif "v1_0_5_hex_metatable" in sigs or has_error_trap or "container_deflate_buffer_decoder" in sigs:
        obf_ver = "NerixLua V1.0.5"
    else:
        obf_ver = None

    return AntiTamperSummary(
        detected=bool(layers),
        obfuscator_version=obf_ver,
        layers=layers,
        failure_text=failure_text,
        nonce=nonce,
        check_modules=check_modules,
        selftest_statement_count=len(selftest_stmts),
        has_error_trap=has_error_trap,
        outer_guards=outer_guards,
    )


def simplify_and_format_anti_tamper(
    anti_tamper_chunk: Chunk,
    summary: AntiTamperSummary,
    settings: EngineSettings,
) -> str:
    """Run safe static simplification passes on the isolated anti-tamper AST and format Lua."""
    work_chunk = clone_ast(anti_tamper_chunk)
    ctx = PipelineContext(
        original_source="",
        settings=settings,
        lex_result=LexResult(tokens=[], dialect_hints=set()),
        chunk=work_chunk,
        dialect_hints=set(),
        scope=analyze_scopes(work_chunk),
    )

    passes = [
        StringRecoveryPass(),
        ConstantFoldingPass(),
        ExpressionSimplificationPass(),
        ControlFlowAnalysisPass(),
        VariableAnalysisPass(),
    ]
    max_rounds = max(1, settings.max_fixpoint_iterations)
    for round_idx in range(1, max_rounds + 1):
        changed = 0
        for p in passes:
            opts: dict[str, Any] = {}
            if p.name == "variable_analysis":
                opts["rename_obfuscated_locals"] = settings.rename_obfuscated_locals
                opts["_allow_rename"] = False
            rep = p.run(ctx, opts)
            changed += rep.change_count
        if round_idx == 1 and changed == 0:
            break
        if round_idx > 1 and changed == 0:
            break

    if settings.rename_obfuscated_locals:
        VariableAnalysisPass().run(
            ctx,
            {"rename_obfuscated_locals": True, "_allow_rename": True},
        )

    body_src = generate_source(ctx.chunk, settings=settings)

    header_lines = [
        "-- Nerix Obfuscator Anti-Tamper / Anti-Sandbox Suite (deobfuscated)",
        f"-- Obfuscator Version : {summary.obfuscator_version or 'unknown'}",
        f"-- Detected Layers    : {', '.join(summary.layers) if summary.layers else 'none'}",
    ]
    if summary.obfuscator_version == "NerixLua v1.1":
        header_lines.append("-- Standalone self-test: VM-only unlock callbacks omitted; bootstrap failure guards use error().")
    if summary.nonce:
        header_lines.append(f"-- Session Nonce      : {summary.nonce}")
    if summary.failure_text:
        header_lines.append(f"-- Fault Error Text   : {summary.failure_text}")
    if summary.check_modules:
        header_lines.append(f"-- Check Modules ({len(summary.check_modules):2d}) : {', '.join(summary.check_modules)}")
    if summary.outer_guards:
        header_lines.append("-- Outer VM / Container Guards (implemented in the outer VM loader):")
        for k, desc in summary.outer_guards.items():
            header_lines.append(f"--   * {k}: {desc}")
    header_lines.append("")
    return "\n".join(header_lines) + body_src
