"""Intermediate representations (CFG and basic blocks)."""

from core.intermediate.cfg import (
    BasicBlock,
    CFGEdge,
    ControlFlowGraph,
    FunctionCFG,
    build_cfg,
    cfg_to_dict,
)

__all__ = [
    "BasicBlock",
    "CFGEdge",
    "ControlFlowGraph",
    "FunctionCFG",
    "build_cfg",
    "cfg_to_dict",
]
