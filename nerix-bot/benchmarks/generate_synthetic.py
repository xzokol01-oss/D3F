#!/usr/bin/env python3
"""Deterministic synthetic Lua/Luau benchmark programs.

Generates large, valid Lua 5.1-compatible programs used to stress lexer,
parser, scope analysis, CFG construction and the generator. Output is
byte-for-byte reproducible from the embedded seed. Regenerate with:

    python3 benchmarks/generate_synthetic.py
"""

from __future__ import annotations

import random
from pathlib import Path

HERE = Path(__file__).resolve().parent
OUT = HERE / "synthetic"
SEED = 1347


def _stmt_arith(rng: random.Random, i: int) -> str:
    a, b, c = rng.randint(1, 999), rng.randint(1, 99), rng.randint(1, 50)
    return f"local v{i} = ({a} * {b} + {i}) % {c} + {a % 7}\n"


def gen_large_program(rng: random.Random) -> str:
    rng = random.Random(rng.randint(0, 10**6))
    parts = ["-- Synthetic large benchmark program (deterministic).\n"]
    for i in range(1, 1100):
        parts.append(_stmt_arith(rng, i))
    for k in range(1, 220):
        parts.append(
            f"local function fn{k}(a, b)\n"
            f"    local total = a\n"
            f"    for i = 1, b do\n"
            f"        total = total + (i * {k}) % 17\n"
            f"        if total > {100 + k * 7} then\n"
            f"            total = total - {k}\n"
            f"        end\n"
            f"    end\n"
            f"    return total\n"
            f"end\n"
        )
    for i in range(1, 800):
        parts.append(
            f"local r{i} = fn{(i % 219) + 1}(i, i % 23 + 5)\n"
        )
    parts.append("local acc = 0\n")
    parts.append("for i = 1, 400 do\n")
    parts.append("    acc = acc + fn3(i, 7) % 100\n")
    parts.append("end\n")
    parts.append('print("acc=" .. tostring(acc))\n')
    return "".join(parts)


def gen_deep_nesting(rng: random.Random) -> str:
    rng = random.Random(rng.randint(0, 10**6))
    parts = ["-- Deep nesting benchmark (deterministic).\n"]
    depth = 40
    for i in range(depth):
        parts.append(f"local function nest{i}(x)\n    if x > {i} then\n")
    parts.append("        return x * 2\n")
    for i in range(depth - 1, -1, -1):
        parts.append(f"    else\n        return nest{i}_tail or x + {i}\n    end\nend\n")
    parts.append("local y = nest0(123)\nprint(y)\n")
    return "".join(parts)


def gen_large_tables(rng: random.Random) -> str:
    rng = random.Random(rng.randint(0, 10**6))
    parts = ["-- Large table constructors benchmark (deterministic).\n"]
    parts.append("local big = {\n")
    for i in range(1, 2600):
        parts.append(f"    [{i}] = {{ id = {i}, lane = {i % 16}, tag = \"k{i % 37}\", weight = {i * 3 % 100} }},\n")
    parts.append("}\n")
    parts.append("local total = 0\n")
    parts.append("for i = 1, 800 do\n    total = total + big[i].weight + big[i].id\nend\n")
    parts.append('print("total=" .. tostring(total))\n')
    return "".join(parts)


def gen_heavy_controlflow(rng: random.Random) -> str:
    rng = random.Random(rng.randint(0, 10**6))
    parts = ["-- Heavy control flow benchmark (deterministic).\n"]
    parts.append("local function classify(n)\n")
    for i in range(1, 400):
        parts.append(f"    if n == {i} then return {i * 11 % 97} end\n")
    parts.append("    return n % 7\nend\n")
    parts.append("local hits = 0\n")
    parts.append("for i = 1, 120 do\n")
    parts.append("    for j = 1, 6 do\n")
    parts.append("        if classify(i) > j then hits = hits + 1\n")
    parts.append("        else\n            hits = hits - 1\n        end\n")
    parts.append("    end\n")
    parts.append("end\n")
    parts.append('print("hits=" .. tostring(hits))\n')
    return "".join(parts)


def gen_vm_like_dispatch(rng: random.Random) -> str:
    """Synthetic VM-dispatch-like structure (computed goto via table, big switch)."""
    rng = random.Random(rng.randint(0, 10**6))
    parts = ["-- Synthetic VM-style dispatch benchmark (deterministic).\n"]
    parts.append("local handlers = {}\n")
    for i in range(0, 96):
        parts.append(
            f"handlers[{i}] = function(state, a, b)\n"
            f"    state.accum = (state.accum + a * {i + 1} + b) % 100000\n"
            f"    state.count = state.count + 1\n"
            f"    return state.accum\n"
            f"end\n"
        )
    parts.append("local state = { accum = 0, count = 0 }\n")
    parts.append("local bytecode = {}\n")
    for i in range(1200):
        parts.append(f"bytecode[{i + 1}] = {rng.randint(0, 63)}\n")
    parts.append("for i = 1, #bytecode do\n")
    parts.append("    handlers[bytecode[i]](state, i % 11, i % 7)\n")
    parts.append("end\n")
    parts.append('print("accum=" .. tostring(state.accum))\n')
    return "".join(parts)


GENERATORS = {
    "large_program.lua": gen_large_program,
    "deep_nesting.lua": gen_deep_nesting,
    "large_tables.lua": gen_large_tables,
    "heavy_controlflow.lua": gen_heavy_controlflow,
    "vm_dispatch.lua": gen_vm_like_dispatch,
}


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    rng = random.Random(SEED)
    for name, gen in GENERATORS.items():
        path = OUT / name
        path.write_text(gen(rng), encoding="utf-8")
        print(f"wrote {path} ({path.stat().st_size} bytes)")


if __name__ == "__main__":
    main()
