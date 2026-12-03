# Reports

Analysis, fingerprinting, anti-tamper documentation, and deobfuscation diagnostics for Nerix samples.

## Structure

```
reports/
├── README.md                  # this file
├── main_node_analysis.md      # N001–N004 (V1.0-rc22) quantitative matrix + VM internals
├── beta_node_analysis.md      # N005–N008 (V1.0.5) vs Main comparison + claim evaluation
├── anti_tamper_analysis.md    # 5 anti-tamper layers, 21 self-test modules, and CLI extraction
└── logs/                      # Per-sample pipeline PassReports (verbose logs)
    ├── nerix_31d9a948.log     # 135 protos, 6739 insns, 256/256 handlers
    ├── nerix_b8727d11.log     # 139 protos, 7058 insns, 256/256 handlers
    └── nerix_45f860b9.log     # 136 protos, 6381 insns, 148/148 handlers (NerixLua V1.0.9)
```

## Generating Logs

```bash
python3 main.py samples/N001.lua --verbose 2> reports/logs/N001.log
python3 main.py custom_input.lua --verbose 2> reports/logs/custom.log
# Or JSON report:
python3 main.py input.lua --report-json reports/logs/input.json
```

Each log contains:

- Structural detection (dialect, token count, entropy, large literals)
- Nerix fingerprint (handler table size, wrapper style, `loader_compression`, `intense_vm`, verified signatures)
- Devirtualization stats (`protos_decoded`, `insns_decoded`, `handlers_classified`)
- Anti-tamper summary (`detected`, `layers`, `nonce`, `failure_text`, `check_modules`)
- Follow-up passes (`scope_analysis`, `string_recovery`, `constant_folding`, `expression_simplification`, `controlflow_analysis`, `variable_analysis`, `syntax_validation`)

## Analysis Reports

- **Main Node (`main_node_analysis.md`)** — 2×2 matrix for `V1.0-rc22` (N001–N004): raw sizes, decoded `NRX |` payloads, per-proto `cm` LZ77, 16B `lrotate` checksums, shadow tables, dispatch maps, and polymorphism notes for the corrected `N004` ON/ON submission.
- **Beta Node (`beta_node_analysis.md`)** — Full 2×4 comparison (N001–N004 vs N005–N008): DEFLATE + `buffer` containers, factory handler deduplication, outer `loadstring` shell, empirical verification of vendor claims (“-10% size”, “-30% VM Compression size” verified; “anti-AI” not substantiated).
- **Anti-Tamper Analysis (`anti_tamper_analysis.md`)** — Detailed breakdown of Nerix's 5 anti-tamper layers, 21 runtime self-test modules, and CLI extraction support (paired with [`../anti_tamper.lua`](../anti_tamper.lua)).

## Adding a New Report

1. Deobfuscate: `python3 main.py samples/<ID>.lua -o deobfuscated/matrix/<ID>.lua 2> reports/logs/<ID>.log`
2. Update `sample_manifest.json` with hashes and `identified_structures`
3. Extend `reports/main_node_analysis.md` or `beta_node_analysis.md` with metrics
4. Run `python3 main.py --run-regression` and `python3 -m unittest discover -s tests -v`
