"""Centralized ResearcherGPT FormaTeX Publication & Validation Engine."""

from .engine.template_manager import (
    IEEEProfile,
    AmbiguousProfileError,
    resolve_ieee_profile,
    list_ieee_profiles,
)
from .engine.schema import (
    AuthorInfo,
    BibRecord,
    ContentBlock,
    EquationAsset,
    FigureAsset,
    PaperContent,
    PaperMetadata,
    SectionNode,
    TableAsset,
    CheckStatus,
    IEEEValidationReport,
)

__all__ = [
    "IEEEProfile",
    "AmbiguousProfileError",
    "resolve_ieee_profile",
    "list_ieee_profiles",
    "AuthorInfo",
    "BibRecord",
    "ContentBlock",
    "EquationAsset",
    "FigureAsset",
    "PaperContent",
    "PaperMetadata",
    "SectionNode",
    "TableAsset",
    "CheckStatus",
    "IEEEValidationReport",
]
