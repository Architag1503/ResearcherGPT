"""Centralized IEEE Template & Profile Manager."""

from __future__ import annotations

import os
import re
from functools import lru_cache
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
import yaml
from pydantic import BaseModel, Field


BASE_DIR = Path(__file__).resolve().parent.parent
PROFILES_DIR = BASE_DIR / "profiles"
TEMPLATES_DIR = BASE_DIR / "templates" / "ieee"


class AmbiguousProfileError(ValueError):
    """Raised when caller selects generic 'IEEE' in strict mode without specifying publication subtype."""

    def __init__(self, message: str, options: Optional[List[str]] = None):
        super().__init__(message)
        self.options = options or [
            "ieee_conference",
            "ieee_journal",
            "ieee_transactions",
            "ieee_access",
        ]


class PageGeometrySpec(BaseModel):
    width_pt: float = 612.0
    height_pt: float = 792.0
    columns: int = 2
    top_margin_pt: float = 54.0
    bottom_margin_pt: float = 72.0
    left_margin_pt: float = 45.0
    right_margin_pt: float = 45.0
    column_gap_pt: float = 14.4
    tolerance_pt: float = 12.0


class IEEEProfile(BaseModel):
    """Official IEEE template configuration loaded cleanly from YAML."""

    profile_id: str
    display_name: str
    template_version: str
    document_class: str
    class_options: List[str] = Field(default_factory=list)
    fallback_document_class: Optional[str] = None
    fallback_class_options: List[str] = Field(default_factory=list)
    paper_size: str = "letter"
    page_geometry: PageGeometrySpec
    author_style: str = "ieee_block"
    fallback_author_style: Optional[str] = None
    abstract_placement: str = "after_maketitle"
    fallback_abstract_placement: Optional[str] = None
    requires_keywords: bool = True
    keywords_env: str = "IEEEkeywords"
    fallback_keywords_env: Optional[str] = None
    title_drop_cap: bool = False
    uses_markboth: bool = False
    raises_intro: bool = False
    allows_override_command_lockouts: bool = True
    bibliography_style: str = "IEEEtran"
    caption_position: Dict[str, str] = Field(default_factory=dict)
    section_numbering: str = "roman_upper"
    subsection_numbering: str = "alpha_upper"
    subsubsection_numbering: str = "arabic_paren"
    acknowledgment_heading: str = "\\section*{Acknowledgment}"
    required_packages: List[str] = Field(default_factory=list)
    forbidden_overrides: List[str] = Field(default_factory=list)
    notes: str = ""

    def active_class_and_options(self) -> Tuple[str, List[str], bool]:
        """
        Return (document_class, class_options, used_fallback_class).
        Uses official IEEEtran.cls directly, and checks whether proprietary ieeeaccess.cls is installed.
        """
        if self.document_class == "ieeeaccess":
            access_cls = TEMPLATES_DIR / "access" / "ieeeaccess.cls"
            if access_cls.exists():
                return self.document_class, self.class_options, False
            if self.fallback_document_class:
                return self.fallback_document_class, self.fallback_class_options, True
        return self.document_class, self.class_options, False

    def active_author_style(self) -> str:
        _, _, used_fb = self.active_class_and_options()
        return self.fallback_author_style or self.author_style if used_fb else self.author_style

    def active_abstract_placement(self) -> str:
        _, _, used_fb = self.active_class_and_options()
        return self.fallback_abstract_placement or self.abstract_placement if used_fb else self.abstract_placement

    def active_keywords_env(self) -> str:
        _, _, used_fb = self.active_class_and_options()
        return self.fallback_keywords_env or self.keywords_env if used_fb else self.keywords_env


_PROFILE_ALIASES = {
    "ieee_conference": "ieee_conference",
    "ieee conference": "ieee_conference",
    "ieee-conference": "ieee_conference",
    "conference": "ieee_conference",
    "conf": "ieee_conference",
    "ieee_journal": "ieee_journal",
    "ieee journal": "ieee_journal",
    "ieee-journal": "ieee_journal",
    "journal": "ieee_journal",
    "jrnl": "ieee_journal",
    "ieee_transactions": "ieee_transactions",
    "ieee transactions": "ieee_transactions",
    "ieee-transactions": "ieee_transactions",
    "transactions": "ieee_transactions",
    "trans": "ieee_transactions",
    "compsoc": "ieee_transactions",
    "ieee_access": "ieee_access",
    "ieee access": "ieee_access",
    "ieee-access": "ieee_access",
    "access": "ieee_access",
}


@lru_cache(maxsize=8)
def _load_profile_yaml(profile_id: str) -> IEEEProfile:
    path = PROFILES_DIR / f"{profile_id}.yaml"
    if not path.exists():
        raise FileNotFoundError(f"IEEE profile configuration not found: {path}")
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    return IEEEProfile(**data)


def list_ieee_profiles() -> List[Dict[str, Any]]:
    """Return metadata for all supported IEEE publication profiles."""
    items: List[Dict[str, Any]] = []
    for pid in ("ieee_conference", "ieee_journal", "ieee_transactions", "ieee_access"):
        p = _load_profile_yaml(pid)
        doc_cls, opts, used_fb = p.active_class_and_options()
        items.append(
            {
                "profile_id": p.profile_id,
                "display_name": p.display_name,
                "template_version": p.template_version,
                "document_class": doc_cls,
                "class_options": opts,
                "uses_fallback_class": used_fb,
                "paper_size": p.paper_size,
            }
        )
    return items


def resolve_ieee_profile(
    style_or_profile: Optional[str] = None,
    publication_type: Optional[str] = None,
    *,
    strict: bool = False,
) -> Tuple[IEEEProfile, Optional[str]]:
    """
    Resolve an IEEE profile from explicit subtype or legacy style string.

    When strict=True and caller passes ambiguous bare 'IEEE' / None without publication_type,
    raises AmbiguousProfileError requesting user clarification instead of silently guessing.
    When strict=False (backward-compatible legacy routes), returns ieee_conference with a warning string.
    """
    candidate = (publication_type or "").strip().lower()
    if not candidate:
        raw_style = (style_or_profile or "").strip().lower()
        if raw_style in ("ieee", ""):
            if strict:
                raise AmbiguousProfileError(
                    "Ambiguous IEEE publication format. Please select one of: "
                    "ieee_conference, ieee_journal, ieee_transactions, or ieee_access."
                )
            return (
                _load_profile_yaml("ieee_conference"),
                "Generic 'IEEE' requested without publication_type; defaulted to 'ieee_conference'. "
                "Specify publication_type explicitly (ieee_conference, ieee_journal, ieee_transactions, ieee_access).",
            )
        candidate = raw_style

    normalized = _PROFILE_ALIASES.get(re.sub(r"\s+", " ", candidate))
    if not normalized:
        raise AmbiguousProfileError(
            f"Unsupported IEEE publication profile '{publication_type or style_or_profile}'. "
            "Supported profiles: ieee_conference, ieee_journal, ieee_transactions, ieee_access."
        )

    profile = _load_profile_yaml(normalized)
    warn: Optional[str] = None
    doc_cls, _, used_fb = profile.active_class_and_options()
    if used_fb:
        warn = (
            f"Profile '{profile.profile_id}' uses official '{profile.document_class}' when installed in "
            f"{TEMPLATES_DIR / 'access'}; falling back cleanly to official IEEEtran '{doc_cls}' ({profile.fallback_class_options})."
        )
    return profile, warn


def get_template_class_paths() -> List[Path]:
    """Return paths to official IEEEtran.cls / IEEEtran.bst (and ieeeaccess.cls if present)."""
    paths: List[Path] = []
    for name in ("IEEEtran.cls", "IEEEtran.bst"):
        p = TEMPLATES_DIR / name
        if p.exists():
            paths.append(p)
    access_dir = TEMPLATES_DIR / "access"
    if access_dir.exists():
        for ext in ("*.cls", "*.bst", "*.png", "*.jpg"):
            paths.extend(access_dir.glob(ext))
    return paths


def detect_ieeetran_version() -> str:
    """Inspect official bundled IEEEtran.cls header to return exact class version string."""
    cls_path = TEMPLATES_DIR / "IEEEtran.cls"
    if not cls_path.exists():
        return "IEEEtran-unbundled"
    head = cls_path.read_text(encoding="latin-1")[:800]
    m = re.search(r"IEEEtran\.cls\s+([0-9/]+\s+version\s+[V0-9a-zA-Z.]+)", head)
    return m.group(1).strip() if m else "IEEEtran V1.8b"
