"""Engine settings for Nerix Deobfuscator."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum


class DialectMode(str, Enum):
    AUTO = "auto"
    LUA51 = "lua51"
    LUA52 = "lua52"
    LUA53 = "lua53"
    LUA54 = "lua54"
    LUAU = "luau"


@dataclass(slots=True)
class EngineSettings:
    """Global engine and formatter settings."""

    dialect: DialectMode = DialectMode.AUTO
    indent_width: int = 4
    use_tabs: bool = False
    rename_obfuscated_locals: bool = False
    keep_anti_tamper: bool = False
    extract_anti_tamper: bool = False
    max_fixpoint_iterations: int = 8
    strict_syntax_validation: bool = True
    safe_static_only: bool = True
    verbose: bool = False
    debug: bool = False
    collect_timing: bool = False
    # "standard": balanced speed/recovery with default resource limits.
    # "deep":     maximum recovery; raises fixpoint rounds and MiniLua VM budget.
    analysis_mode: str = "standard"
    max_minilua_steps: int = 60_000_000
    # Keep decoded v1.1 payload branches visible unless optimization is requested.
    optimize_vm_payload: bool = False

    def indent_unit(self) -> str:
        return "\t" if self.use_tabs else (" " * self.indent_width)
