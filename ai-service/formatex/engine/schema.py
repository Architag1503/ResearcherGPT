"""Typed intermediate representation (IR) and validation schemas for ResearcherGPT FormaTeX."""

from __future__ import annotations

from enum import Enum
from typing import Any, Dict, List, Literal, Optional
from pydantic import BaseModel, Field


class CheckStatus(str, Enum):
    """Explicit validation status levels (never falsely set PASS when skipped)."""

    PASS = "PASS"
    FAIL = "FAIL"
    WARNING = "WARNING"
    NOT_APPLICABLE = "NOT_APPLICABLE"


class AuthorInfo(BaseModel):
    """Structured author metadata for IEEE publication blocks."""

    name: str
    affiliation: str = ""
    department: str = ""
    city_country: str = ""
    email: str = ""
    orcid: str = ""
    membership: str = ""  # e.g., "Member, IEEE" or "Fellow, IEEE"
    is_corresponding: bool = False


class PaperMetadata(BaseModel):
    """Document-level publication metadata."""

    title: str
    authors: List[AuthorInfo] = Field(default_factory=list)
    abstract: str = ""
    keywords: List[str] = Field(default_factory=list)
    acknowledgment: str = ""
    publication_profile: str = "ieee_conference"
    running_header_left: str = ""
    running_header_right: str = ""
    manuscript_date: str = ""
    has_explicit_authors: bool = False


class EquationAsset(BaseModel):
    """Normalized mathematical equation metadata."""

    eq_id: str
    latex: str
    label: str = ""
    numbered: bool = True
    multiline: bool = False
    is_wide: bool = False


class FigureAsset(BaseModel):
    """Normalized figure asset metadata."""

    fig_id: str
    caption: str = "System architecture and workflow."
    label: str = ""
    kind: Literal["image", "tikz", "mermaid", "ascii"] = "image"
    source_path: str = ""
    tikz_code: str = ""
    raw_source: str = ""
    span_two_columns: bool = False
    width_ratio: float = 0.92
    placement: str = "!t"


class TableAsset(BaseModel):
    """Normalized table asset metadata."""

    table_id: str
    caption: str = "Experimental Evaluation Summary"
    label: str = ""
    headers: List[str] = Field(default_factory=list)
    rows: List[List[str]] = Field(default_factory=list)
    span_two_columns: bool = False
    use_tabularx: bool = True
    placement: str = "!t"
    font_size: str = "footnotesize"


class ContentBlock(BaseModel):
    """Atomic ordered block within a section."""

    block_type: Literal["paragraph", "equation", "figure", "table", "algorithm", "list"]
    text: str = ""
    items: List[str] = Field(default_factory=list)
    ordered_list: bool = False
    equation: Optional[EquationAsset] = None
    figure: Optional[FigureAsset] = None
    table: Optional[TableAsset] = None
    algorithm_title: str = ""
    algorithm_body: str = ""


class SectionNode(BaseModel):
    """Hierarchical section node enforcing IEEE section -> subsection -> subsubsection tree."""

    section_id: str
    level: int = Field(default=1, ge=1, le=3)
    title: str
    is_unnumbered: bool = False
    blocks: List[ContentBlock] = Field(default_factory=list)
    subsections: List["SectionNode"] = Field(default_factory=list)


class BibRecord(BaseModel):
    """Grounded bibliography entry used to emit verified IEEEtran BibTeX."""

    bib_key: str
    index: int
    entry_type: Literal["article", "inproceedings", "book", "misc", "techreport"] = "misc"
    authors: str = ""
    title: str = ""
    venue: str = ""
    year: str = ""
    volume: str = ""
    number: str = ""
    pages: str = ""
    doi: str = ""
    url: str = ""
    raw_text: str = ""


class PaperContent(BaseModel):
    """Complete structured academic manuscript IR separating content from LaTeX template layout."""

    metadata: PaperMetadata
    sections: List[SectionNode] = Field(default_factory=list)
    references: List[BibRecord] = Field(default_factory=list)
    appendix_sections: List[SectionNode] = Field(default_factory=list)
    stripped_layout_overrides: List[str] = Field(default_factory=list)
    normalization_warnings: List[str] = Field(default_factory=list)


class ValidationCheckItem(BaseModel):
    """Individual named validation check outcome."""

    name: str
    category: str
    status: CheckStatus
    message: str
    details: Dict[str, Any] = Field(default_factory=dict)


class IEEEValidationReport(BaseModel):
    """Complete post-generation & post-compilation IEEE formatting validation report."""

    profile_id: str
    profile_display_name: str
    template_version: str
    latex_class_version: str
    compiler_engine: str = "none"
    overall_status: CheckStatus = CheckStatus.FAIL
    compilation_status: CheckStatus = CheckStatus.NOT_APPLICABLE
    pdf_validation_status: CheckStatus = CheckStatus.NOT_APPLICABLE
    checks: Dict[str, CheckStatus] = Field(default_factory=dict)
    check_items: List[ValidationCheckItem] = Field(default_factory=list)
    unresolved_warnings: List[str] = Field(default_factory=list)
    errors: List[str] = Field(default_factory=list)
    automatic_corrections: List[str] = Field(default_factory=list)
    disclaimer: str = (
        "Internal structural and layout validation only; passing checks do not constitute official IEEE peer-review acceptance."
    )
