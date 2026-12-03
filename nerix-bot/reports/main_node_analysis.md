# Nerix Main Node Analysis Report (`N001`–`N004`)

- **Baseline Input**: `fixtures/n001_baseline_input.lua` (`568 B`, SHA-256 `94f2b5d25903f73be5159c4ad9df81163f24db7f5ba147efca186da811147099`)
- **Observed Main Node Version**: `NerixLua V1.0-rc22` (header `-- Protected Using NerixLua V1 [https://nerixlua.xyz]`)
- **Main Node Matrix Complete (`N001`–`N004`)**:
  - `N001`: `VM Compression=OFF`, `Intense VM=OFF`
  - `N002`: `VM Compression=ON`, `Intense VM=OFF`
  - `N003`: `VM Compression=OFF`, `Intense VM=ON`
  - `N004`: `VM Compression=ON`, `Intense VM=ON`

> **N004 correction (2026-11-28):** The previous `N004` artifact was replaced with the newly supplied ON/ON sample. Its submitted configuration is authoritative. The old anomaly qualification no longer applies to the matrix metadata.

---

## 1. Experimentally Confirmed Findings

### 1.1 Static Structural and Recovery Metrics

| Metric | `N001` (`OFF / OFF`) | `N002` (`ON / OFF`) | `N003` (`OFF / ON`) | `N004` (`ON / ON`) |
|---|---:|---:|---:|---:|
| Raw obfuscated file size (bytes) | `235,304` | `239,926` (`+1.96%`) | `252,060` (`+7.12%`) | **`256,234` (`+8.90%`)** |
| Line count | `2` | `2` | `2` | `2` |
| Token count | `47,165` | `47,840` | `48,026` | **`48,960`** |
| AST strings: count / total bytes | `191 / 113,860` | `219 / 118,700` | `206 / 126,049` | **`204 / 128,849`** |
| Strings `>=500 B`: count / total bytes | `90 / 113,486` | `111 / 117,096` | `102 / 125,331` | **`104 / 127,914`** |
| Function expressions | `281` | `287` | `286` | **`281`** |
| Table constructors / maximum fields | `176 / 383` | `184 / 373` | `188 / 399` | **`191 / 373`** |
| Shannon entropy | `6.219` | `6.235` | `6.228` | **`6.236`** |
| Prototypes / decoded instructions | `137 / 5,587` | `138 / 5,645` | `146 / 5,741` | **`139 / 5,595`** |
| Raw decoded instruction words | `22,348 B` | `22,580 B` | `22,964 B` | **`22,380 B`** |
| Decoded constant uses (`int / string / float`) | `1,097 (308 / 759 / 30)` | `1,091 (297 / 764 / 30)` | `1,120 (333 / 757 / 30)` | **`1,106 (303 / 773 / 30)`** |
| Handler pool / classified dispatch slots | `143 / 256` | `143 / 256` | `148 / 256` | **`148 / 256`** |
| Handler modes (`STK / SHARED / REG / SUPEROP`) | `110 / 26 / 111 / 9` | `115 / 22 / 109 / 10` | `114 / 25 / 102 / 15` | **`106 / 27 / 101 / 22`** |
| Recovered clean Lua | `476 B` | `476 B` | `476 B` | **`476 B`** |

The corrected `N004` is `256,234 B`, SHA-256 `a5a8400b41c23830448d9c95933231a2f0514ef2149c920f52f0971146743c12`. It is `4,174 B` (`1.66%`) larger than `N003` and devirtualizes to the same baseline behavior.

### 1.2 Corrected N004 Fingerprint

The corrected ON/ON sample has the following independently observed structures:

- Main-node return-call wrapper and Base90 `NRX |` payload family.
- Intense VM 16-byte per-prototype header and `bit32.lrotate` rolling checksum.
- Intense VM shadow-table/runtime integrity verification.
- Four-argument compact call trampoline.
- Intense step-negation variant.
- `148`-entry core handler pool mapped across all `256` dispatch slots.
- Shuffled prototype descriptor layout with a `256`-instruction key block.
- `139` decoded prototypes and `5,595` decoded instructions.
- Full `256/256` handler classification with `22` fused superoperator slots.
- Exact recovery of the controlled baseline program after self-test and pure-decoy removal.

The direct prototype-reading loop remains an internal encoding detail and is not used to override the submitted `VM Compression=ON` setting. Matrix labels describe the settings used to generate each submitted artifact.

---

## 2. Common Main Node VM Structures

1. **Outer wrapper and encoded payload**
   - Two-line wrapper: banner followed by a large local table and return call.
   - Custom radix-90 decoding of the `NRX |` payload and auxiliary VM buffers.
2. **Anti-tamper bootstrap**
   - Runtime self-test prototypes, PRNG state checks, delayed tail decoding, and VM-fault paths.
3. **Polymorphic build traits**
   - Dispatch trampoline arity, descriptor indices, key-block size, opcode-map layout, counter encoding, and dead-tail templates vary between builds and are not reliable toggle identifiers by themselves.
4. **Complete static recovery**
   - MiniLua bootstrap extraction discovers the runtime schema and handlers without executing untrusted native Lua.
   - All four Main samples classify every dispatch slot and lift to syntax-valid Lua with baseline-equivalent output.

---

## 3. Toggle Findings

### 3.1 VM Compression

`N002` and the corrected `N004` occupy the two `VM Compression=ON` matrix positions. `N002` visibly uses the `cm` mode loader with per-prototype LZ77/XOR handling. The corrected `N004` combines its submitted compression setting with Intense VM and a different polymorphic loader shape. Reports therefore retain the declared ON/ON configuration rather than inferring the user-selected setting from one loader signature.

### 3.2 Intense VM

Both `N003` and corrected `N004` consistently show:

- 16-byte prototype metadata with an `lrotate` integrity checksum;
- shadow copies and rolling runtime integrity cursors;
- a `148`-entry handler pool;
- more fused superoperators than the non-Intense builds; and
- hardened control-flow/handler variants.

The corrected sample also confirms that a four-argument trampoline and step-negation can occur in an Intense build. These are polymorphic output traits, not standalone configuration flags.

---

## 4. Verification

The corrected sample was processed with:

```bash
python3 main.py samples/N004.lua -o deobfuscated/matrix/N004.lua --report --verbose
python3 main.py --run-regression
```

Recovery result:

- syntax valid;
- `139` prototypes lifted;
- `5,595` instructions decoded;
- `256/256` handlers classified;
- no unknown handlers; and
- output equivalent to `fixtures/n001_baseline_input.lua` (`sum=284`, labels `27,60,84,113`).
