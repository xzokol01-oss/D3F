"""Pipeline pass configuration and ordering rules."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass(slots=True)
class PassConfig:
    """Configuration for an individual pipeline pass."""

    name: str
    enabled: bool = True
    options: dict[str, Any] = field(default_factory=dict)


DEFAULT_PASS_ORDER: tuple[str, ...] = (
    "structural_detection",
    "nerix_fingerprint",
    "nerix_devirtualize",
    "scope_analysis",
    "string_recovery",
    "constant_folding",
    "expression_simplification",
    "controlflow_analysis",
    "variable_analysis",
    "syntax_validation",
)


@dataclass(slots=True)
class PipelineConfig:
    """Configurable ordered sequence of analysis and transformation passes."""

    passes: list[PassConfig] = field(default_factory=list)

    def is_enabled(self, pass_name: str) -> bool:
        for item in self.passes:
            if item.name == pass_name:
                return item.enabled
        return False

    def enable(self, pass_name: str) -> None:
        for item in self.passes:
            if item.name == pass_name:
                item.enabled = True
                return
        self.passes.append(PassConfig(name=pass_name, enabled=True))

    def disable(self, pass_name: str) -> None:
        for item in self.passes:
            if item.name == pass_name:
                item.enabled = False
                return

    def set_only(self, pass_names: list[str]) -> None:
        allowed = set(pass_names)
        for item in self.passes:
            item.enabled = item.name in allowed

    def reorder(self, new_order: list[str]) -> None:
        by_name = {item.name: item for item in self.passes}
        reordered: list[PassConfig] = []
        for name in new_order:
            if name not in by_name:
                raise ValueError(f"Unknown pipeline pass: {name!r}")
            reordered.append(by_name.pop(name))
        reordered.extend(by_name.values())
        self.passes = reordered

    def get_options(self, pass_name: str) -> dict[str, Any]:
        for item in self.passes:
            if item.name == pass_name:
                return item.options
        return {}


def default_pipeline_config(
    *,
    enable_renaming: bool = False,
    keep_anti_tamper: bool = False,
    extract_anti_tamper: bool = False,
    disabled_passes: set[str] | None = None,
    only_passes: list[str] | None = None,
) -> PipelineConfig:
    """Create a default pipeline configuration."""
    disabled = disabled_passes or set()
    passes: list[PassConfig] = []
    for name in DEFAULT_PASS_ORDER:
        options: dict[str, Any] = {}
        if name == "variable_analysis":
            options["rename_obfuscated_locals"] = enable_renaming
        elif name == "nerix_devirtualize":
            options["strip_selftest"] = not keep_anti_tamper
            options["extract_anti_tamper"] = extract_anti_tamper
        passes.append(
            PassConfig(
                name=name,
                enabled=(name not in disabled),
                options=options,
            )
        )
    cfg = PipelineConfig(passes=passes)
    if only_passes:
        cfg.set_only(only_passes)
    return cfg
