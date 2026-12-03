# Deobfuscated Outputs

Clean Lua/Luau sources recovered by the Nerix Deobfuscator. Every file here is the direct output of `python3 main.py` → `formatter/generator.py` and passes `core/analysis/validator.py` (re-lex + re-parse).

## Layout

```
deobfuscated/
├── README.md          # this file
├── matrix/            # Controlled baseline matrix (fixtures/n001_baseline_input.lua)
│   ├── N001.lua       # Main  V1.0-rc22  OFF/OFF  (143 handlers, 137 protos)
│   ├── N002.lua       # Main  V1.0-rc22  ON /OFF  (per-proto LZ77, 4-arg trampoline)
│   ├── N003.lua       # Main  V1.0-rc22  OFF/ON  (Intense VM, 16B lrotate + shadow)
│   ├── N004.lua       # Main  V1.0-rc22  ON /ON  (corrected ON/ON submission)
│   ├── N005.lua       # Beta  V1.0.5     OFF/OFF  (factory handlers, DEFLATE buffer)
│   ├── N006.lua       # Beta  V1.0.5     ON /OFF  (outer DEFLATE loadstring + per-proto)
│   ├── N007.lua       # Beta  V1.0.5     OFF/ON  (factory + Intense)
│   └── N008.lua       # Beta  V1.0.5     ON /ON  (all layers)
└── custom/
    ├── nerix_31d9a948.lua   # 135 protos / 6739 insns → print("pengu is a good girl")
    └── nerix_b8727d11.lua   # 139 protos / 7058 insns → Roblox UI, 9-property fix (Counter, Text, Parent, Name, ResetOnSpawn, Result, WaitForChild, Connect)
```

## Matrix

All 8 matrix samples share the same original source (`fixtures/n001_baseline_input.lua`, 568 B, `sum=284, labels=NerixMatrix:27,60,84,113`). The deobfuscated outputs differ only by deterministic variable naming:

| File | VM Compression | Intense VM | Channel | Version | Raw Size | Protos |
|------|---|---|---|---|---|---|
| `matrix/N001.lua` | OFF | OFF | Main | V1.0-rc22 | 235,304 | 137 |
| `matrix/N002.lua` | ON | OFF | Main | V1.0-rc22 | 239,926 | 138 |
| `matrix/N003.lua` | OFF | ON | Main | V1.0-rc22 | 252,060 | 146 |
| `matrix/N004.lua` | ON | ON | Main | V1.0-rc22 | 256,234 | 139 |
| `matrix/N005.lua` | OFF | OFF | Beta | V1.0.5 | 200,295 | 136 |
| `matrix/N006.lua` | ON | OFF | Beta | V1.0.5 | 157,867 | 136 |
| `matrix/N007.lua` | OFF | ON | Beta | V1.0.5 | 206,465 | 136 |
| `matrix/N008.lua` | ON | ON | Beta | V1.0.5 | 153,650 | 136 |

See `reports/main_node_analysis.md` and `reports/beta_node_analysis.md` for full metrics, and `reports/logs/` for per-sample PassReports.

## Custom Submissions

| File | Description | Result | Log |
|------|---|---|---|
| `custom/nerix_31d9a948.lua` | Minimal test (`print`) wrapped in V1.0.5 DEFLATE container, 135 protos | `print("pengu is a good girl")` | `reports/logs/nerix_31d9a948.log` |
| `custom/nerix_b8727d11.lua` | Roblox UI (Players/TweenService, Counter, MaxCount) — 139 protos / 7058 insns, 9-property generic deobfuscation fix | 62-line clean Luau (all 9 statements restored) | `reports/logs/nerix_b8727d11.log` |

## Regeneration

```bash
# Matrix (example)
python3 main.py samples/N001.lua -o deobfuscated/matrix/N001.lua --verbose

# Custom
python3 main.py <input>.lua -o deobfuscated/custom/<name>.lua --verbose 2> reports/logs/<name>.log
```

Regression tests compare `expected/` (canonical) ↔ regenerated output: `python3 main.py --run-regression`
