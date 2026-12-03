"""Deobfuscation analysis and transformation passes."""

from deobfuscation.constants.folder import ConstantFoldingPass
from deobfuscation.controlflow.analyzer import ControlFlowAnalysisPass
from deobfuscation.expressions.simplifier import ExpressionSimplificationPass
from deobfuscation.nerix.devirtualizer import NerixDevirtualizePass
from deobfuscation.nerix.fingerprint import NerixFingerprintPass
from deobfuscation.passes import (
    StructuralDetectionPass,
    SyntaxValidationPass,
    build_default_passes,
    build_pipeline,
)
from deobfuscation.strings.decoder import StringRecoveryPass
from deobfuscation.variables.analyzer import VariableAnalysisPass

__all__ = [
    "ConstantFoldingPass",
    "ControlFlowAnalysisPass",
    "ExpressionSimplificationPass",
    "NerixDevirtualizePass",
    "NerixFingerprintPass",
    "StringRecoveryPass",
    "StructuralDetectionPass",
    "SyntaxValidationPass",
    "VariableAnalysisPass",
    "build_default_passes",
    "build_pipeline",
]
