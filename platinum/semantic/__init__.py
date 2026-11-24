"""Semantic analysis package for Platinum AST nodes."""

from platinum.semantic.diagnostics import SemanticDiagnostic, Severity
from platinum.semantic.symbols import Scope, ScopeKind, Symbol, SymbolKind
from platinum.semantic.analyzer import SemanticAnalyzer, SemanticResult
from platinum.semantic.types import (
    SemanticType,
    BUILTIN_TYPES,
    UNKNOWN,
    ERROR,
)

__all__ = [
    "SemanticDiagnostic",
    "Severity",
    "Scope",
    "ScopeKind",
    "Symbol",
    "SymbolKind",
    "SemanticAnalyzer",
    "SemanticResult",
    "SemanticType",
    "BUILTIN_TYPES",
    "UNKNOWN",
    "ERROR",
]
