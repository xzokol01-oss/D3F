"""Control-flow analysis and safe dead-branch / dead-code simplification."""

from __future__ import annotations

from typing import Any

from core.ast.nodes import (
    Block,
    BreakStmt,
    Chunk,
    ContinueStmt,
    DoStmt,
    EmptyStmt,
    FunctionDeclStmt,
    GenericForStmt,
    GotoStmt,
    IfClause,
    IfStmt,
    LabelStmt,
    LocalStmt,
    NodeTransformer,
    NodeVisitor,
    NumericForStmt,
    RepeatStmt,
    ReturnStmt,
    Statement,
    WhileStmt,
)
from core.intermediate.cfg import build_cfg
from core.pipeline.pass_base import AnalysisPass, PassReport, PipelineContext
from deobfuscation.purity import is_truthy_constant


class _LabelOrDeclScanner(NodeVisitor):
    def __init__(self) -> None:
        self.has_label = False
        self.has_local_decl = False

    def visit_LabelStmt(self, node: LabelStmt) -> None:
        self.has_label = True

    def visit_LocalStmt(self, node: LocalStmt) -> None:
        self.has_local_decl = True

    def visit_FunctionDeclStmt(self, node: FunctionDeclStmt) -> None:
        if node.is_local:
            self.has_local_decl = True


def _contains_label(node: Block | Statement) -> bool:
    scanner = _LabelOrDeclScanner()
    scanner.visit(node)
    return scanner.has_label


def _contains_top_level_local(block: Block) -> bool:
    return any(
        isinstance(s, LocalStmt) or (isinstance(s, FunctionDeclStmt) and s.is_local)
        for s in block.statements
    )


class _ControlFlowSimplifier(NodeTransformer):
    def __init__(self) -> None:
        self.changes = 0

    def visit_Block(self, node: Block) -> Block:
        new_stmts: list[Statement] = []
        terminated = False

        for stmt in node.statements:
            if terminated:
                if _contains_label(stmt):
                    # Preserve block containing a label reachable via goto
                    terminated = False
                else:
                    self.changes += 1
                    continue

            transformed = self.visit(stmt)
            if transformed is None:
                continue
            if isinstance(transformed, list):
                for item in transformed:
                    if isinstance(item, EmptyStmt):
                        self.changes += 1
                        continue
                    new_stmts.append(item)
                    if isinstance(item, (ReturnStmt, BreakStmt, ContinueStmt, GotoStmt)):
                        terminated = True
            else:
                if isinstance(transformed, EmptyStmt):
                    self.changes += 1
                    continue
                new_stmts.append(transformed)
                if isinstance(transformed, (ReturnStmt, BreakStmt, ContinueStmt, GotoStmt)):
                    terminated = True

        node.statements = new_stmts
        return node

    def visit_DoStmt(self, node: DoStmt) -> Statement | list[Statement] | None:
        self.generic_visit(node)
        if not node.body.statements:
            self.changes += 1
            return None
        has_return = any(isinstance(s, ReturnStmt) for s in node.body.statements)
        if not has_return and not _contains_top_level_local(node.body) and not _contains_label(node.body):
            self.changes += 1
            return node.body.statements
        return node

    def visit_WhileStmt(self, node: WhileStmt) -> Statement | None:
        self.generic_visit(node)
        truthy = is_truthy_constant(node.condition)
        if truthy is False and not _contains_label(node.body):
            self.changes += 1
            return None
        return node

    def visit_IfStmt(self, node: IfStmt) -> Statement | list[Statement] | None:
        self.generic_visit(node)
        new_clauses: list[IfClause] = []
        chosen_block: Block | None = None

        for clause in node.clauses:
            truthy = is_truthy_constant(clause.condition)
            if truthy is False:
                if _contains_label(clause.body):
                    new_clauses.append(clause)
                else:
                    self.changes += 1
                    continue
            elif truthy is True:
                if not new_clauses:
                    # First branch is always true -> collapse whole IfStmt to this block
                    chosen_block = clause.body
                    break
                else:
                    # Reached an always-true elseif after an uncertain earlier branch -> becomes `else`
                    self.changes += 1
                    node.clauses = new_clauses
                    node.else_body = clause.body
                    return node
            else:
                new_clauses.append(clause)

        if chosen_block is not None:
            # Ensure earlier dropped false branches didn't hold labels (already checked)
            self.changes += 1
            if not chosen_block.statements:
                return None
            if not _contains_top_level_local(chosen_block):
                return chosen_block.statements
            return DoStmt(body=chosen_block, span=node.span)

        if not new_clauses:
            self.changes += 1
            if node.else_body is None or not node.else_body.statements:
                return None
            if not _contains_top_level_local(node.else_body):
                return node.else_body.statements
            return DoStmt(body=node.else_body, span=node.span)

        node.clauses = new_clauses
        return node


class ControlFlowAnalysisPass(AnalysisPass):
    """Builds CFG, detects dispatcher/dead blocks, and safely prunes constant control flow."""

    name = "controlflow_analysis"

    def run(self, ctx: PipelineContext, options: dict[str, Any]) -> PassReport:
        simplifier = _ControlFlowSimplifier()
        simplifier.visit(ctx.chunk)

        cfg = build_cfg(ctx.chunk)
        ctx.cfg = cfg

        detected: list[str] = []
        unresolved: list[str] = []
        total_unreachable = 0
        for fn_cfg in cfg.functions:
            total_unreachable += len(fn_cfg.unreachable_block_ids)
            for cand in fn_cfg.dispatcher_candidates:
                desc = f"{cand['kind']} in {fn_cfg.name}"
                detected.append(desc)
                unresolved.append(f"Unrewritten dispatcher candidate ({desc}) preserved intact")

        if total_unreachable:
            detected.append(f"unreachable_cfg_blocks ({total_unreachable})")

        changed: list[str] = []
        if simplifier.changes:
            changed.append(f"Simplified {simplifier.changes} dead/constant control-flow construct(s)")

        return PassReport(
            pass_name=self.name,
            executed=True,
            detected=detected,
            changed=changed,
            change_count=simplifier.changes,
            unresolved=unresolved,
            verified=True,
            metadata={
                "function_cfg_count": len(cfg.functions),
                "max_cyclomatic_complexity": max((f.cyclomatic_complexity for f in cfg.functions), default=1),
            },
        )
