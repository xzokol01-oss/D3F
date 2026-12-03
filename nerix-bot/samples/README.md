# Samples

Exact, unmodified obfuscated inputs from Nerix Obfuscator — never edit after receipt.

## Controlled Matrix (N001–N008)

All 8 share `fixtures/n001_baseline_input.lua` (568 B). Full devirtualization verified (`276–254 KB` → `476–478 B` clean Lua, 256/256 handlers).

| ID | VM Compression | Intense VM | Channel | Version | File | Status |
|---|---|---|---|---|---|---|
| N001 | OFF | OFF | Main | V1.0-rc22 | `samples/N001.lua` (235,304 B) | ✅ Verified |
| N002 | ON | OFF | Main | V1.0-rc22 | `samples/N002.lua` (239,926 B) | ✅ Verified |
| N003 | OFF | ON | Main | V1.0-rc22 | `samples/N003.lua` (252,060 B) | ✅ Verified |
| N004 | ON | ON | Main | V1.0-rc22 | `samples/N004.lua` (256,234 B) | ✅ Verified |
| N005 | OFF | OFF | Beta | V1.0.5 | `samples/N005.lua` (200,295 B) | ✅ Verified |
| N006 | ON | OFF | Beta | V1.0.5 | `samples/N006.lua` (157,867 B) | ✅ Verified |
| N007 | OFF | ON | Beta | V1.0.5 | `samples/N007.lua` (206,465 B) | ✅ Verified |
| N008 | ON | ON | Beta | V1.0.5 | `samples/N008.lua` (153,650 B) | ✅ Verified |

Clean outputs: `deobfuscated/matrix/N*.lua` and canonical `expected/N*.lua`.

## Custom Submissions

Not part of the matrix; deobfuscated via same pipeline:

| File | Channel | Description |
|------|---------|-------------|
| `samples/nerix_31d9a948_obfuscated_deobf.lua` | Beta V1.0.5 | Minimal test (`print`) — legacy duplicate, see `deobfuscated/custom/` |
| *(custom inputs)* | — | Add new obfuscated files here, register in `sample_manifest.json`, output to `deobfuscated/custom/` |

## Rules

1. Never modify an existing `samples/*.lua` after commit.
2. Every sample must be registered in `sample_manifest.json` with `sample_sha256`, `obfuscated_output_bytes`, `nerix_settings`, `identified_structures`, and `regression_status`.
3. Run `python3 main.py --run-regression` after adding.
