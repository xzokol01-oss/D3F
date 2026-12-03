"""Nerix-specific fingerprinting, VM devirtualization, and bytecode lifting analyzers."""

from deobfuscation.nerix.extractor import DecodedInsn, DecodedProto, ExtractedNerixVM, extract_nerix_vm
from deobfuscation.nerix.fingerprint import NerixFingerprintPass, NerixFingerprintResult, detect_nerix_v1
from deobfuscation.nerix.lifter import lift_nerix_vm
from deobfuscation.nerix.devirtualizer import NerixDevirtualizePass

__all__ = [
    "DecodedInsn",
    "DecodedProto",
    "ExtractedNerixVM",
    "NerixDevirtualizePass",
    "NerixFingerprintPass",
    "NerixFingerprintResult",
    "detect_nerix_v1",
    "extract_nerix_vm",
    "lift_nerix_vm",
]
