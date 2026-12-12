"""
Expose actionable diagnostics for public, source-bound CRD compilation.
"""

from __future__ import annotations


class CompilationError(ValueError):
    """
    Signal an invalid source, ambiguous owner or rejected compiled artifact.
    """
