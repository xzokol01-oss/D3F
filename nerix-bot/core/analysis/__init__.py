"""Static analysis modules: dialect/structure detection, scope binding, validation."""

from core.analysis.detector import DetectionReport, StructuralDetector, detect_structure
from core.analysis.scope import FunctionInfo, Scope, ScopeAnalysisResult, ScopeAnalyzer, VariableSymbol, analyze_scopes
from core.analysis.validator import SyntaxValidationResult, validate_ast, validate_source

__all__ = [
    "DetectionReport",
    "FunctionInfo",
    "Scope",
    "ScopeAnalysisResult",
    "ScopeAnalyzer",
    "StructuralDetector",
    "SyntaxValidationResult",
    "VariableSymbol",
    "analyze_scopes",
    "detect_structure",
    "validate_ast",
    "validate_source",
]
