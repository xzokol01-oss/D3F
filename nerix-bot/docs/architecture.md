# Nerix Deobfuscator Architecture

## Design Principles

1. **Static-First & Zero Untrusted Execution**: All lexing, parsing, constant folding, string decoding, and CFG construction operate purely statically without executing obfuscated input code.
2. **Exact Lua/Luau Semantics**: Transformations preserve multi-return truncation (`ParenExpr`), operator precedence/associativity, metamethod-sensitive boundaries, `repeat ... until` scoping, and arbitrary byte-level string payloads (`raw_bytes`).
3. **Auditability & Preservation**: Every pipeline pass emits a `PassReport` tracking `detected`, `changed`, `unresolved`, and `verified`. Unknown or unverified structures (such as unrecognized VM dispatchers) are preserved intact and explicitly reported.

## Processing Pipeline

1. **Lexical Analysis (`core/lexer/`)**:
   - Lua 5.1–5.4 & Luau tokens (decimal/hex/binary numbers, `_` digit separators, short & long `[=[...]=]` strings, `\ddd`, `\xHH`, `\u{...}`, `\z`, Luau interpolated backtick strings, compound assignments, bitwise ops, attributes `@`).
2. **Syntactic Analysis & AST (`core/parser/`, `core/ast/`)**:
   - Recursive-descent statement parser + Pratt expression parser.
   - Contextual handling of `continue`, `goto`, `type`, `export type`, `::label::` vs `expr :: Type`, and Luau `if ... then ... else ...` expressions.
3. **Structural Detection & Fingerprinting (`core/analysis/detector.py`, `deobfuscation/nerix/fingerprint.py`)**:
   - Distinguishes confirmed syntax markers from heuristic obfuscation metrics (entropy, IIFE count, large tables/strings, branch chains, confusing identifiers).
   - Empirically classifies `NerixLua V1` (`V1.0-rc22`, `V1.0.5`, `V1.0.9`) wrapper style, version/channel tags, 3-arg V1.0.9 bitpack factory tables (`v1_0_9_bitpack_vm`), per-proto LZ77 `VM Compression` loops, outer DEFLATE + `loadstring` wrappers, and `Intense VM` hardening signatures (`16`-byte `lrotate` checksums, shadow-table integrity guards, handler step negation).
4. **Nerix V1 VM Devirtualizer (`deobfuscation/nerix/`)**:
   - `minilua.py` & `extractor.py`: Runs a sandboxed Lua runtime up to VM entry (`MiniLuaStop`), discovers state schemas (`VMFieldSchema`), `P[1..12]` descriptor layouts, key block sizes, `KDEC`/`PRNG`/jump tables, V1.0.9 `D`-permutation maps and `token_fn` state trackers, decodes bitpack superop virtual slots (`extra_slots`), and unpacks all prototypes and `DECRYPT_TAIL` regions.
   - `opcodes.py`: Slices decoy branches, step counters (`u - -1` / `0 - (-u - 1)`), token/tamper checks, and CRT noise from handlers, splits standard and V1.0.9 bitpacked `SUPEROP` sequences (`do ... end` blocks), detects swapped non-commutative stack binary ops, and classifies all handler opcodes (`STK`/`REG`/`SHARED`).
   - `lifter.py` & `devirtualizer.py`: Lifts decoded instructions through CFG/region structuring (`NumericForStmt`, `GenericForStmt`, `WhileStmt`, `IfStmt`), strips self-test preambles, and eliminates pure dead decoy trees (including env aliases and unescaped pure `setmetatable({}, {__call = ...})` dispatchers).
5. **Scope & Closure Analysis (`core/analysis/scope.py`)**:
   - Tracks lexical scopes, variable reads/writes, `is_upvalue`, function boundaries, shadowed stdlib globals (`string`, `table`, `bit32`, `math`), and `_ENV`/`_G` accesses.
6. **Iterative Simplification Passes (`deobfuscation/`)**:
   - `string_recovery`: escape normalization, static `string.char`, `string.reverse`, `string.len`, `string.byte`, and `table.concat`.
   - `constant_folding`: immutable local scalar propagation, arithmetic/bitwise/comparison folding, and deterministic `bit32.*` / `math.*` folding.
   - `expression_simplification`: short-circuit boolean ops, `not (a == b)`, Luau `if` expressions, and verified immutable constant table indexing.
   - `controlflow_analysis`: CFG construction (`core/intermediate/cfg.py`), unreachable post-terminator statement pruning, constant `if`/`while` simplification, and dispatcher candidate flagging.
   - `variable_analysis`: side-effect-safe unused local removal and optional deterministic renaming (`--rename`) of obfuscated local identifiers.
7. **Code Generation & Validation (`formatter/generator.py`, `core/analysis/validator.py`)**:
   - Precedence-aware Lua/Luau source emitter followed by re-lex/re-parse and AST invariant validation.

## Supported NerixLua V1 Versions

- **Main Node (`NerixLua V1.0-rc22`, `N001`–`N004`)**: Base90 `NRX |` containers, 4/5-arg dispatch trampolines, per-proto LZ77/XOR (`cm`), and Intense VM (`16`-byte `lrotate` + shadow tables).
- **Beta Node (`NerixLua V1.0.5`, `N005`–`N008`)**: RFC-1951 DEFLATE `buffer` containers, outer `loadstring` shell, handler factories, folded constant arithmetic, and `error_trap_check`.
- **NerixLua V1.0.9 (`V1.0.9`)**: 3-arg factory handlers with per-instruction `D`-permuted slot indexing, token-gated (`token_fn` + `track_tbl`) `KDEC` decryption (Formula A & B), and bitpacked multi-operation superoperators (`bxor` + `extract` / `band`+`rshift` / `floor`+`mod`).
