"""Diff generation and safe proposal validation for CodeAtlas."""

from .patches import (
    PatchProposal,
    PatchResult,
    SourceSpan,
    TestFixture,
    ValidationResult,
    apply_proposal,
    generate_unified_diff,
    sha256_source,
)

__all__ = [
    "PatchProposal",
    "PatchResult",
    "SourceSpan",
    "TestFixture",
    "ValidationResult",
    "apply_proposal",
    "generate_unified_diff",
    "sha256_source",
]
