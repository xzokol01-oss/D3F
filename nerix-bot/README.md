# Nerix Deobfuscator

Modular static-analysis-first deobfuscator for **Nerix Obfuscator**
(`NerixLua V1.0-rc22`, `V1.0.5 Beta`, `V1.0.9`, tested `V1.1` variants). Parses Lua 5.1–5.4 + Luau,
fingerprints the VM, executes the bootstrap in a sandboxed MiniLua runtime,
classifies every handler, and lifts bytecode back to clean Lua with semantic
equivalence.

## Features

- Full VM devirtualization for all supported Nerix versions.
- MiniLua bootstrap with bounded step budget and stop hook.
- Anti-tamper detection, preservation (`--keep-anti-tamper`), and extraction
  (`--extract-anti-tamper PATH`).
- Handler classification including superoperators, decoy slicing, and
  V1.0.9 bitpacked `D`-permuted dispatch.
- Lua/Luau lexer, Pratt parser, scope/upvalue/CFG analysis, and
  precedence-safe code generation.
- Pass-report auditing with bounded fixpoint simplification.

### V1.1 recovery and extraction

V1.1 recovery discovers the per-script VM layout, instruction permutations,
handler behavior and sealed-constant keys rather than matching sample payloads.
Hoisted instruction-descriptor aliases are normalized before classifying register
method calls. All four supplied v1.1 samples have recovery/extraction regressions;
this is not a guarantee of support for every future or untested variant.

Recovered v1.1 payloads retain decoded branches by default. For example, a constant
comparison retains both arms rather than becoming just its observable print.
Use `--optimize-vm-payload` to request constant propagation and branch pruning.
Recovery cannot reconstruct source removed by the obfuscator itself.

The extracted v1.1 self-test retains its environment checks but omits the two
VM-only constant-unlock callbacks. Its shared bootstrap failure thunk is replaced
with `error()`, so the extracted code does not depend on randomized globals in the
original loader. Outer container/VM guards are inventoried in comments, not copied
as runnable loader code. Roblox-specific checks still require a matching Roblox
environment; standalone extraction does not make those checks portable to plain Lua.

## Project Layout

```
nerix-deobfuscator/
├── main.py                 # CLI entry point
├── anti_tamper.lua         # Standalone extracted anti-tamper suite
├── core/                   # Lexer, parser, AST, analysis, CFG, pipeline
├── deobfuscation/          # Strings, constants, expressions, control flow,
│                           # variables, and Nerix VM devirtualization
├── formatter/              # Precedence-aware source generator
├── config/                 # Engine settings and pipeline configuration
├── regression/             # Fixture and sample regression runner
├── benchmarks/             # Performance harness and synthetic inputs
├── docs/                   # Architecture and performance notes
├── tests/                  # Unit and integration tests
├── samples/                # Obfuscated inputs (N001–N008)
├── expected/               # Canonical expected outputs
├── fixtures/               # Baseline source and Luau fixtures
├── deobfuscated/           # Clean recovered outputs
└── reports/                # Analysis reports and logs
```

## Quick Start

```bash
python3 --version  # 3.10+

# Deobfuscate one sample
python3 main.py samples/N001.lua -o deobfuscated/matrix/N001.lua

# Preserve or extract the anti-tamper suite
python3 main.py samples/N008.lua --keep-anti-tamper -o with_anti_tamper.lua
python3 main.py samples/N008.lua --rename -o deobfuscated/matrix/N008.lua \
  --extract-anti-tamper anti_tamper.lua

# Inspect
python3 main.py samples/N001.lua --report --ast --ir --verbose
python3 main.py samples/N001.lua --validate-only

# Regressions and tests
python3 main.py --run-regression
python3 -m unittest discover -s tests
```

## CLI Reference

The CLI prints a live execution flow to stderr by default: lexer/parser stages,
each completed pass and its change count, refinement rounds, code generation,
validation, output paths, and total elapsed seconds. A long-running stage reports
its duration when it finishes. Lua written to stdout is never mixed with these
messages. Use `--quiet` to hide the flow, or `--verbose` for detailed findings.
JSON reports include aggregated per-stage timings in `stage_timings`.

```
positional:
  input                 Path to input Lua/Luau file

optional:
  --quiet               Hide progress and timing logs (not errors)
  -o, --output PATH     Write recovered source to file (default: stdout)
  -v, --verbose         Pass-by-pass diagnostics to stderr
  --dialect MODE        auto | lua51 | lua52 | lua53 | lua54 | luau
  --passes LIST         Run only comma-separated passes
  --disable-pass NAME   Exclude a pass (repeatable)
  --list-passes         Show pipeline order
  --indent N            Spaces per indentation level (default: 4)
  --tabs                Use tab indentation
  --rename              Deterministically rename obfuscated locals
  --keep-anti-tamper    Preserve the embedded anti-tamper preamble
  --extract-anti-tamper PATH
                        Write the standalone anti-tamper module to PATH
  --analysis-mode MODE  standard (default) or deep
  --max-minilua-steps N Override the MiniLua VM step budget
  --max-iterations N    Fixpoint rounds (default: 8)
  --optimize-vm-payload Fold constants/prune branches in recovered v1.1 payloads
  --report / --report-json PATH
  --ast / --ast-json PATH
  --ir / --ir-json PATH
  --validate-only       Validate syntax and AST invariants
  --run-regression      Run fixture and sample suite
  --debug               Full stack traces and pass metadata
```

Pipeline order:

```
structural_detection -> nerix_fingerprint -> nerix_devirtualize ->
scope_analysis -> string_recovery -> constant_folding ->
expression_simplification -> controlflow_analysis ->
variable_analysis -> syntax_validation
```

## Performance

The MiniLua VM bootstrap dominates runtime. Recent interpreter work caches lexical
variable resolution per AST node and environment depth, reducing repeated
frame-chain walks. Standard and deep analysis modes remain available:

- `standard`: 60,000,000 MiniLua steps (default).
- `deep`: 240,000,000 MiniLua steps and more fixpoint rounds.

## Testing

```bash
python3 main.py --run-regression
python3 -m unittest discover -s tests -v
```

The matrix samples (N001–N008) are verified against `expected/` and execute to
the same result as `fixtures/n001_baseline_input.lua`.
