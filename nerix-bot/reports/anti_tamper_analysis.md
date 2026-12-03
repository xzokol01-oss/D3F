# Nerix Obfuscator Anti-Tamper Architecture (`V1.0-rc22` & `V1.0.5`)

Standalone extracted Lua implementation: [`anti_tamper.lua`](../anti_tamper.lua) (deobfuscated via `python3 main.py samples/N008.lua --rename --extract-anti-tamper anti_tamper.lua`).

---

## 1. Multi-Layer Protection Overview

Across Main Node (`NerixLua V1.0-rc22`, `N001`–`N004`) and Beta Node (`NerixLua V1.0.5`, `N005`–`N008`), Nerix composes up to **five distinct anti-tamper / anti-hook / anti-sandbox guards**:

| Layer ID | Scope / Build Condition | Purpose & Implementation |
|---|---|---|
| `outer_container_checksum` | Beta `VM Compression = ON` (`N006`, `N008`) | Unpacks Base90 payload through an LCG stream (`P = P * 48271 % 2147483647`, `(byte - P % 251) % 256`), validates two rolling 32-bit checksums (`r`, `x`) across compressed bytes, checks `buffer.readu32 == z`, inflates via RFC-1951 DEFLATE, checks exact output byte length `#out == B`, and calls `pcall(loadstring, out)`. |
| `intense_vm_integrity` | `Intense VM = ON` (`N003`, `N004`, `N007`, `N008`) | Expands per-prototype header stride from `12` to `16` bytes (`pe` checksum verified against `(bxor(lrotate(ph, 5), word) * mult + add) % 2^32` over metadata and every instruction word `c[1..cn]`), verifies live tables against frozen shadow tables (`ecursor`, `kcursor`, `ncursor`), and authenticates constant-string calls with `bit32.bxor` index tokens. |
| `decrypt_tail_gate` | All builds (`N001`–`N008`) | `proto[1]` starts with `DECRYPT_TAIL`, decrypting tail bytecode words with a PRNG stream immediately before instantiating and running the self-test preamble. |
| `vm_selftest_suite` | All builds (`N001`–`N008`) | ~`134`-prototype Lua/Luau runtime & anti-sandbox verification module (`proto[2]`..`proto[135]`) executing 21 environment checks, raising `"VM fault <NONCE_TAG>"` when `>= 2` checks fail. |
| `error_trap_check` | Beta `V1.0.5` (`N005`–`N008`) | Additional post-selftest trap verifying `getfenv().pcall(getfenv().error, "")` returns `false` (catching hooked `pcall`/`error` shims), then gating user code inside the `else` branch. |

---

## 2. The 21-Module Runtime Anti-Tamper / Anti-Sandbox Suite

Both `V1.0-rc22` and `V1.0.5` execute the same 21 check modules (first running all enabled modules unconditionally, then running an 8-check deterministic pseudo-random subset seeded from the build's 12-character session nonce):

1. `nonce` — verifies the 12-char alphanumeric nonce (`[0-9A-Z]`, hash `mod 2147483647`).
2. `buffer` — exercises Luau `buffer.create`, `len`, `writeu8`/`readu8`, `readf32`, `writef64`/`readf64`, `copy`, `fromstring`, `readstring`, `tostring`.
3. `meta` — tests locked metatable behavior (`__index`, `__tostring`, `__concat`, `__metatable="locked"`, `next`, `__newindex`, `__len`, `__call`, `__iter`) plus `pcall`/`setmetatable` traps.
4. `random` — tests `Random.new(seed)` reproducibility and range bounds (`NextInteger`, `NextNumber`).
5. `extra-libraries` — exercises `bit32.countrz`, `utf8.codes`/`len`, `Enum`, `RunService`, `Instance`, `task`, and `debug.traceback`.
6. `datatypes` — checks Luau `Vector2`, `Vector3`, `UDim`, `UDim2`, `Color3`, `CFrame`, and `typeof`.
7. `enum-lookup` — verifies `Enum` item resolution and error behavior.
8. `runservice` — checks Roblox `RunService` (`Heartbeat`, `RenderStepped`/`Stepped`, `IsStudio`/`IsRunning`).
9. `instances` — creates/inspects `Instance.new("Folder")` (`NrxProbeChild`, parent/hierarchy checks).
10. `traceback-shape` — validates `debug.traceback` stack formatting (`NrxTraceA` / `NrxTraceB`).
11. `ray-geometry` — checks `Ray.new` unit direction / `ClosestPoint` / `Distance`.
12. `terrain-geometry` — checks `Region3` / `Vector3` terrain geometry invariants.
13. `color` — checks `Color3.new` / `fromRGB` / `ToHex` (`"785FAC"`).
14. `coroutine` — verifies `coroutine.create`, `resume`, `yield`, `status` (`suspended`/`dead`), `running`, `close`.
15. `task` — tests `task.wait`, `task.defer`, `task.delay`, `task.cancel`.
16. `bit32` — tests `lshift`, `rshift`, `band`, `bor`, `bxor`, `rrotate`, `arshift`, `tonumber(..., 16)`.
17. `workspace` — checks `workspace` / `Workspace` identity and service lookup.
18. `loadstring` — executes dynamic probes (`return 'hbalk'`, `return '%s'`, syntax error handling).
19. `host` — tests host global integrity and trap callbacks (`host.trap.*`).
20. `debugsource` — inspects `debug.info` / stack source strings (`[string "..."]`).
21. `executor` — checks Roblox executor environments (`iscclosure`/`isexecutorclosure` (`executor.iec`), `cloneref`/`compareinstances` (`executor.cloneref`), `hookfunction` vs C-closures).

---

## 3. `V1.0-rc22` vs `V1.0.5` Hardening Differences

`V1.0.5` hardened the embedded self-test relative to `V1.0-rc22` by:
- Replacing literal string fault IDs (`"meta.b.iter"`, `"executor.iec"`, `"executor.cloneref"`) with 32-bit integer tags (e.g., `1272485872`, `1198247816`, `1669926355` in `N008`; `133361231`, `1650325313`, `266647184` in `N005`).
- Removing explicit `VERSION` and `NONCE` table fields from the returned module object and randomizing per-build method/config keys (e.g., in `anti_tamper.lua`: `rH`=`mode`, `rr`=`compat`, `rn`=`failureText`, `rO`=`faults`, `rd`=`_STEPS`, `rh`=`probeNonce`, `ry`=`_run`, `rE`=`_fail`, `rY`=`_pass`, `re`=`run`).
- Wrapping the protected user payload directly inside the `else` block of the `error_trap_check` guard instead of letting execution fall through linearly.

---

## 4. CLI & Pipeline Support

```bash
# Default behavior: strip anti-tamper preamble and recover clean user code
python3 main.py samples/N008.lua --rename -o recovered.lua

# Preserve the deobfuscated anti-tamper preamble alongside user code
python3 main.py samples/N008.lua --rename --keep-anti-tamper -o with_anti_tamper.lua

# Extract ONLY the standalone anti-tamper Lua module while recovering clean user code
python3 main.py samples/N008.lua --rename -o recovered.lua --extract-anti-tamper anti_tamper.lua

# Inspect detected anti_tamper summary in JSON reports
python3 main.py samples/N008.lua --report-json report.json -o recovered.lua
```
