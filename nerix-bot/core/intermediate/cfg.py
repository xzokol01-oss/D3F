"""Control-Flow Graph (CFG) intermediate representation over Lua/Luau AST."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from core.ast.nodes import (
    Block,
    BreakStmt,
    Chunk,
    ContinueStmt,
    DoStmt,
    Expr,
    FunctionBody,
    FunctionDeclStmt,
    FunctionExpr,
    GenericForStmt,
    GotoStmt,
    IfStmt,
    LabelStmt,
    NodeVisitor,
    NumericForStmt,
    RepeatStmt,
    ReturnStmt,
    Statement,
    WhileStmt,
)


@dataclass(slots=True)
class CFGEdge:
    """Directed edge between basic blocks."""

    target_id: int
    kind: str  # "fallthrough" | "true" | "false" | "loop_back" | "break" | "continue" | "goto"


@dataclass(slots=True)
class BasicBlock:
    """Single basic block containing straight-line AST statements."""

    block_id: int
    label: str
    statements: list[Statement] = field(default_factory=list)
    outgoing: list[CFGEdge] = field(default_factory=list)
    incoming: list[int] = field(default_factory=list)
    condition: Expr | None = None
    is_entry: bool = False
    is_exit: bool = False
    reachable: bool = True


@dataclass(slots=True)
class FunctionCFG:
    """CFG for one chunk or function body."""

    name: str
    entry_id: int
    exit_id: int
    blocks: dict[int, BasicBlock]
    unreachable_block_ids: list[int] = field(default_factory=list)
    cyclomatic_complexity: int = 1
    dispatcher_candidates: list[dict[str, Any]] = field(default_factory=list)


@dataclass(slots=True)
class ControlFlowGraph:
    """Collection of CFGs across the entire chunk and all nested functions."""

    functions: list[FunctionCFG] = field(default_factory=list)


class _FunctionCFGBuilder:
    """Builds a structured CFG for a single FunctionBody / Chunk Block."""

    def __init__(self, name: str) -> None:
        self.name = name
        self._next_id = 0
        self.blocks: dict[int, BasicBlock] = {}
        self.entry = self._new_block("entry", is_entry=True)
        self.exit = self._new_block("exit", is_exit=True)
        self._loop_stack: list[tuple[BasicBlock, BasicBlock]] = []  # (continue_target, break_target)
        self._labels: dict[str, BasicBlock] = {}
        self._pending_gotos: list[tuple[BasicBlock, str]] = []
        self.dispatcher_candidates: list[dict[str, Any]] = []

    def _new_block(self, label: str, *, is_entry: bool = False, is_exit: bool = False) -> BasicBlock:
        bid = self._next_id
        self._next_id += 1
        blk = BasicBlock(block_id=bid, label=label, is_entry=is_entry, is_exit=is_exit)
        self.blocks[bid] = blk
        return blk

    def _connect(self, src: BasicBlock, dst: BasicBlock, kind: str) -> None:
        src.outgoing.append(CFGEdge(target_id=dst.block_id, kind=kind))
        dst.incoming.append(src.block_id)

    def build(self, block: Block) -> FunctionCFG:
        cur = self._build_block(block, self.entry)
        if cur is not None:
            self._connect(cur, self.exit, "fallthrough")

        for src_blk, label_name in self._pending_gotos:
            target = self._labels.get(label_name)
            if target is not None:
                self._connect(src_blk, target, "goto")

        self._mark_reachability()
        unreachable = [b.block_id for b in self.blocks.values() if not b.reachable and not b.is_exit]

        # McCabe cyclomatic complexity over reachable subgraph: E - N + 2
        reachable_blocks = [b for b in self.blocks.values() if b.reachable]
        edge_count = sum(len(b.outgoing) for b in reachable_blocks)
        node_count = len(reachable_blocks)
        complexity = max(1, edge_count - node_count + 2) if node_count > 0 else 1

        return FunctionCFG(
            name=self.name,
            entry_id=self.entry.block_id,
            exit_id=self.exit.block_id,
            blocks=self.blocks,
            unreachable_block_ids=unreachable,
            cyclomatic_complexity=complexity,
            dispatcher_candidates=self.dispatcher_candidates,
        )

    def _mark_reachability(self) -> None:
        for b in self.blocks.values():
            b.reachable = False
        stack = [self.entry.block_id]
        while stack:
            bid = stack.pop()
            blk = self.blocks[bid]
            if blk.reachable:
                continue
            blk.reachable = True
            for edge in blk.outgoing:
                stack.append(edge.target_id)

    def _build_block(self, block: Block, current: BasicBlock | None) -> BasicBlock | None:
        cur = current
        for stmt in block.statements:
            if cur is None:
                # Code after return/break/continue/goto becomes an unreachable basic block
                cur = self._new_block("unreachable")

            if isinstance(stmt, DoStmt):
                cur = self._build_block(stmt.body, cur)
            elif isinstance(stmt, LabelStmt):
                lbl_blk = self._new_block(f"label:{stmt.name}")
                self._labels[stmt.name] = lbl_blk
                self._connect(cur, lbl_blk, "fallthrough")
                cur = lbl_blk
            elif isinstance(stmt, GotoStmt):
                cur.statements.append(stmt)
                self._pending_gotos.append((cur, stmt.label))
                cur = None
            elif isinstance(stmt, ReturnStmt):
                cur.statements.append(stmt)
                self._connect(cur, self.exit, "return")
                cur = None
            elif isinstance(stmt, BreakStmt):
                cur.statements.append(stmt)
                if self._loop_stack:
                    _, break_target = self._loop_stack[-1]
                    self._connect(cur, break_target, "break")
                cur = None
            elif isinstance(stmt, ContinueStmt):
                cur.statements.append(stmt)
                if self._loop_stack:
                    cont_target, _ = self._loop_stack[-1]
                    self._connect(cur, cont_target, "continue")
                cur = None
            elif isinstance(stmt, IfStmt):
                cur = self._build_if(stmt, cur)
            elif isinstance(stmt, WhileStmt):
                cur = self._build_while(stmt, cur)
            elif isinstance(stmt, RepeatStmt):
                cur = self._build_repeat(stmt, cur)
            elif isinstance(stmt, (NumericForStmt, GenericForStmt)):
                cur = self._build_for(stmt, cur)
            else:
                cur.statements.append(stmt)
        return cur

    def _build_if(self, stmt: IfStmt, current: BasicBlock) -> BasicBlock | None:
        if len(stmt.clauses) >= 6:
            self.dispatcher_candidates.append(
                {
                    "kind": "multi_branch_if",
                    "clauses": len(stmt.clauses),
                    "in_loop": bool(self._loop_stack),
                }
            )
        merge = self._new_block("if_merge")
        any_fallthrough = False
        cur_cond_blk = current

        for idx, clause in enumerate(stmt.clauses):
            cur_cond_blk.condition = clause.condition
            then_blk = self._new_block(f"if_then_{idx}")
            self._connect(cur_cond_blk, then_blk, "true")
            then_end = self._build_block(clause.body, then_blk)
            if then_end is not None:
                self._connect(then_end, merge, "fallthrough")
                any_fallthrough = True

            next_alt = self._new_block(f"if_alt_{idx}")
            self._connect(cur_cond_blk, next_alt, "false")
            cur_cond_blk = next_alt

        if stmt.else_body is not None:
            else_end = self._build_block(stmt.else_body, cur_cond_blk)
            if else_end is not None:
                self._connect(else_end, merge, "fallthrough")
                any_fallthrough = True
        else:
            self._connect(cur_cond_blk, merge, "fallthrough")
            any_fallthrough = True

        if not any_fallthrough:
            self.blocks.pop(merge.block_id, None)
            return None
        return merge

    def _build_while(self, stmt: WhileStmt, current: BasicBlock) -> BasicBlock:
        header = self._new_block("while_header")
        header.condition = stmt.condition
        body_blk = self._new_block("while_body")
        after = self._new_block("while_after")

        self._connect(current, header, "fallthrough")
        self._connect(header, body_blk, "true")
        self._connect(header, after, "false")

        self._loop_stack.append((header, after))
        try:
            body_end = self._build_block(stmt.body, body_blk)
        finally:
            self._loop_stack.pop()

        if body_end is not None:
            self._connect(body_end, header, "loop_back")

        # Heuristic flag for state-machine loops containing large if/elseif dispatchers
        if any(isinstance(s, IfStmt) and len(s.clauses) >= 6 for s in stmt.body.statements):
            self.dispatcher_candidates.append(
                {
                    "kind": "while_state_dispatcher_candidate",
                    "block_id": header.block_id,
                }
            )
        return after

    def _build_repeat(self, stmt: RepeatStmt, current: BasicBlock) -> BasicBlock:
        body_blk = self._new_block("repeat_body")
        cond_blk = self._new_block("repeat_until")
        cond_blk.condition = stmt.condition
        after = self._new_block("repeat_after")

        self._connect(current, body_blk, "fallthrough")
        self._loop_stack.append((cond_blk, after))
        try:
            body_end = self._build_block(stmt.body, body_blk)
        finally:
            self._loop_stack.pop()

        if body_end is not None:
            self._connect(body_end, cond_blk, "fallthrough")

        self._connect(cond_blk, after, "true")
        self._connect(cond_blk, body_blk, "false")
        return after

    def _build_for(self, stmt: NumericForStmt | GenericForStmt, current: BasicBlock) -> BasicBlock:
        header = self._new_block("for_header")
        body_blk = self._new_block("for_body")
        after = self._new_block("for_after")

        self._connect(current, header, "fallthrough")
        self._connect(header, body_blk, "true")
        self._connect(header, after, "false")

        self._loop_stack.append((header, after))
        try:
            body_end = self._build_block(stmt.body, body_blk)
        finally:
            self._loop_stack.pop()

        if body_end is not None:
            self._connect(body_end, header, "loop_back")
        return after


class _ChunkCFGCollector(NodeVisitor):
    def __init__(self) -> None:
        self.cfgs: list[FunctionCFG] = []

    def visit_Chunk(self, node: Chunk) -> None:
        self.cfgs.append(_FunctionCFGBuilder("<chunk>").build(node.body))
        self.generic_visit(node)

    def visit_FunctionDeclStmt(self, node: FunctionDeclStmt) -> None:
        fname = ".".join(node.name.parts) + (f":{node.name.method}" if node.name.method else "")
        self.cfgs.append(_FunctionCFGBuilder(fname).build(node.body.body))
        self.visit(node.body)

    def visit_FunctionExpr(self, node: FunctionExpr) -> None:
        self.cfgs.append(_FunctionCFGBuilder("<anonymous>").build(node.body.body))
        self.visit(node.body)

    def visit_FunctionBody(self, node: FunctionBody) -> None:
        self.visit(node.body)


def build_cfg(chunk: Chunk) -> ControlFlowGraph:
    """Construct CFGs for chunk and all nested functions."""
    collector = _ChunkCFGCollector()
    collector.visit(chunk)
    return ControlFlowGraph(functions=collector.cfgs)


def cfg_to_dict(cfg: ControlFlowGraph) -> dict[str, Any]:
    """Serialize CFG to JSON-friendly dictionary."""
    return {
        "functions": [
            {
                "name": fn.name,
                "entry_id": fn.entry_id,
                "exit_id": fn.exit_id,
                "cyclomatic_complexity": fn.cyclomatic_complexity,
                "unreachable_block_ids": fn.unreachable_block_ids,
                "dispatcher_candidates": fn.dispatcher_candidates,
                "blocks": [
                    {
                        "id": blk.block_id,
                        "label": blk.label,
                        "statement_count": len(blk.statements),
                        "reachable": blk.reachable,
                        "outgoing": [{"target": e.target_id, "kind": e.kind} for e in blk.outgoing],
                    }
                    for blk in fn.blocks.values()
                ],
            }
            for fn in cfg.functions
        ]
    }
