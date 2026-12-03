# Nerix Beta Node Analysis Report (`N005`–`N008`)

- **Baseline Input**: `fixtures/n001_baseline_input.lua` (`568 B`, SHA-256 `94f2b5d25903f73be5159c4ad9df81163f24db7f5ba147efca186da811147099`)
- **Observed Beta Node Version**: `NerixLua V1.0.5` (header `-- Protected Using NerixLua V1.0.5 [https://nerixlua.xyz]`)
- **Complete Beta Node Matrix (`N005`–`N008`)**:
  - `N005`: `samples/N005.lua` (`VM Compression=OFF`, `Intense VM=OFF`) -> `expected/N005.lua` (`478 B`)
  - `N006`: `samples/N006.lua` (`VM Compression=ON`, `Intense VM=OFF`) -> `expected/N006.lua` (`478 B`)
  - `N007`: `samples/N007.lua` (`VM Compression=OFF`, `Intense VM=ON`) -> `expected/N007.lua` (`478 B`)
  - `N008`: `samples/N008.lua` (`VM Compression=ON`, `Intense VM=ON`) -> `expected/N008.lua` (`478 B`)

---

## 1. Full 2×4 Quantitative Matrix: Main (`N001`–`N004`) vs Beta (`N005`–`N008`)

| Metric | Main `N001` (`OFF/OFF`) | Beta `N005` (`OFF/OFF`) | Main `N002` (`ON/OFF`) | Beta `N006` (`ON/OFF`) | Main `N003` (`OFF/ON`) | Beta `N007` (`OFF/ON`) | Main `N004` (`ON/ON`) | Beta `N008` (`ON/ON`) |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Raw file size (bytes) | `235,304` | **`200,295`** (`-14.88%`) | `239,926` | **`157,867`** (`-34.20%`) | `252,060` | **`206,465`** (`-18.09%`) | `256,234` | **`153,650`** (`-40.04%`) |
| Unwrapped inner VM (bytes) | — | — | — | `206,387` | — | — | — | `205,990` |
| Line count | `2` | `3` | `2` | `3` (inner `3`) | `2` | `3` | `2` | `3` (inner `3`) |
| Token count | `47,165` | `64,545` | `47,840` | `3,626` (inner `64,877`) | `48,026` | `67,949` | `48,960` | `3,749` (inner `69,335`) |
| AST `StringLiteral` count / sum | `191` / `113,860 B` | `152` / `86,741 B` | `219` / `118,700 B` | `150` / `150,957 B` | `206` / `126,049 B` | `156` / `86,361 B` | `204` / `128,849 B` | `165` / `146,477 B` |
| AST `FunctionExpr` count | `281` | `385` | `287` | `5` (inner `387`) | `286` | `395` | `281` | `5` (inner `403`) |
| AST `TableConstructorExpr` | `176` | `157` | `184` | `18` (inner `159`) | `188` | `165` | `191` | `18` (inner `166`) |
| Shannon entropy | `6.219` | `6.151` | `6.235` | `6.496` (inner `6.167`) | `6.228` | `6.132` | `6.236` | `6.498` (inner `6.112`) |
| Outer DEFLATE + `loadstring` | No | No | No | **Yes** | No | No | No | **Yes** |
| Inner container compression | Whole LZ77 | DEFLATE `buffer` | Whole LZ77 | DEFLATE `buffer` | Whole LZ77 | DEFLATE `buffer` | Whole LZ77 | DEFLATE `buffer` |
| VM Compression setting | OFF | OFF | ON | **ON** | OFF | OFF | ON | **ON** |
| Intense VM (16B `lrotate` + shadow) | No | No | No | No | Yes | **Yes** | Yes | **Yes** |
| Handler pool / factories | `143` inline | `145` / `152` | `143` inline | `145` / `152` | `148` inline | `145` / `155` | `148` inline | `149` / `159` |
| Step trampoline / `dk_block` | `5-arg` / `512` | `4-arg` / `512` | `4-arg` / `384` | `4-arg` / `384` | `4-arg` / `768` | `4-arg` / `256` | `4-arg` / `256` | `4-arg` / `512` |
| Decoded protos / insns | `137` / `5,587` | `136` / `6,735` | `138` / `5,645` | `136` / `6,757` | `146` / `5,741` | `136` / `6,550` | `139` / `5,595` | `136` / `6,631` |
| Constants (`int / str / float`) | `308/759/30` | `383/667/30` | `297/764/30` | `383/667/30` | `333/757/30` | `383/667/30` | `303/773/30` | `383/667/30` |
| Handlers (`STK/SHARED/REG/SUPER`) | `110/26/111/9` | `122/19/105/10` | `115/22/109/10` | `105/24/113/14` | `114/25/102/15` | `113/30/100/13` | `106/27/101/22` | `101/22/114/19` |
| Recovered clean Lua size | `476 B` | `478 B` | `476 B` | `478 B` | `476 B` | `478 B` | `476 B` | `478 B` |

---

## 2. Empirical Evaluation of Beta Node (`NerixLua V1.0.5`) Developer Claims

1. **"Output size reduced by 10%" — EMPIRICALLY VERIFIED**:
   - `OFF / OFF`: `200,295 B` (`N005`) vs `235,304 B` (`N001`) = **`-14.88%`**.
   - `OFF / ON`: `206,465 B` (`N007`) vs `252,060 B` (`N003`) = **`-18.09%`**.
   - Driven by replacing ~`143–148` duplicated inline `function(st, arg)` closures with `152–159` compact 1-arg factory builders (`Q[k](Z)`), plus RFC-1951 DEFLATE packing into Luau `buffer`s.
2. **"VM Compression output size reduced by 30%" — EMPIRICALLY VERIFIED**:
   - `ON / OFF`: `157,867 B` (`N006`) vs `239,926 B` (`N002`) = **`-34.20%`** (`-21.18%` vs Beta `N005`).
   - `ON / ON`: `153,650 B` (`N008`) vs `256,234 B` (`N004`) = **`-40.04%`** (`-25.58%` vs Beta `N007`).
   - Achieved by wrapping the **entire** ~`206 KB` `V1.0.5` VM inside an outer Base90 + LCG (`P * 48271 % 2147483647`) + RFC-1951 DEFLATE `loadstring` container **in addition to** inner per-proto LZ77/XOR bytecode compression (`per_proto_lz77_bytecode_compression`).
3. **"Improved protection against static analytics / AI agents / overall security" — NOT SUBSTANTIATED against AST-lifting devirtualizers**:
   - Static token/string heuristics fail directly on `N006` and `N008` outer shells (`3,626–3,749` tokens, `handler_table_size=0` statically) and see folded arithmetic expressions (`((a - b) // c)`) on `N005`–`N008`, **but** running the outer shell under bounded `MiniLua` (`load`/`loadstring` + Luau `buffer`), applying AST constant-arithmetic folding (`fold_const_arith`), and slicing handler ASTs recovers `256/256` opcodes and `136/136` prototypes across **all four** Beta configurations (`N005`–`N008`) down to identical `478 B` source with 100% runtime equivalence.
4. **"Improved performance"**: Not benchmarked under native Roblox/Luau runtime; static container inflation adds an initial Base90 + LCG + DEFLATE + `loadstring` startup cost on `ON` builds (`N006`, `N008`).

---

## 3. Architectural Breakdown Across `N005`–`N008`

1. **`N005` (`OFF / OFF`, `200,295 B`)**:
   - Introduced hex-keyed metatable wrapper (`setmetatable({[0x2c]=function...})`), folded `//` integer constants, `152` shared 1-arg handler factories, Base90 + RFC-1951 DEFLATE into Luau `buffer`s, 6-way byte permutation `QQ` + 3-state dispatcher `J`, and a **21-module Roblox/Luau anti-sandbox selftest** wrapping user code inside its `else` branch.
2. **`N006` (`ON / OFF`, `157,867 B`)**:
   - Added the outer Base90 + LCG (`48271 % 2147483647`) + dual-checksum + RFC-1951 DEFLATE `loadstring` shell over a `206,387 B` inner VM with active `per_proto_lz77_bytecode_compression`, `dk_block=384`, `q + perm_tbl[ki]` `LOADK` permutation, unary step counters (`-(-p[95] - 1)`), bounds-guarded unconditional jumps, and `SUPEROP:STK_LOADBOOL/LOADNIL+STK_UNOP`.
3. **`N007` (`OFF / ON`, `206,465 B`)**:
   - Combines `V1.0.5` factories (`155` factories -> `145` handler entries) + DEFLATE `buffer` container with Intense VM (`16`-byte `bit32.lrotate` proto checksums + shadow-table anti-hook verification), `dk_block=256`, and hoisted `local M = ST.STK` handle aliases inside `SUPEROP:STK_GETLOCAL+STK_UNOP` (`#`, `not`) and `SUPEROP:STK_GETLOCAL+STK_SETTABLE_POP_VK`.
   - Fixed `_split_superop_segments` to track aliased `STK`/`SP` top pushes (`_stmt_pushes_top`) before unary ops or `local x = STK[SP]`, and updated `_normalize_with_aliases` to propagate outer table-handle aliases (`M -> STK`) into superop sub-segments.
4. **`N008` (`ON / ON`, `153,650 B`)**:
   - Like the corrected Main `N004`, Beta `N008` occupies the ON/ON matrix position. In Beta, all three implementation layers are directly visible simultaneously: outer DEFLATE `loadstring` (`153,650 B` -> `205,990 B` inner VM), inner per-proto LZ77/XOR (`cm`), and Intense VM (`149` handler entries / `159` factories, `lrotate` checksums, shadow verification, `19` superop slots across `10` unique kinds), while recovering cleanly to `expected/N008.lua` (`478 B`).
