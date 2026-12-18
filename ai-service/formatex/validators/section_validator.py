"""Validator 5: IEEE Document Structure, Hierarchy & Section Command Enforcement."""

from __future__ import annotations

import re
from typing import List
from ..engine.schema import CheckStatus, ValidationCheckItem
from ..engine.template_manager import IEEEProfile


def validate_sections(latex: str, profile: IEEEProfile) -> List[ValidationCheckItem]:
    items: List[ValidationCheckItem] = []

    has_title = bool(re.search(r"\\title\{[\s\S]+?\}", latex))
    has_author = bool(re.search(r"\\author\{[\s\S]+?\}", latex))
    has_abs = bool(re.search(r"\\begin\{abstract\}[\s\S]+?\\end\{abstract\}", latex))
    kw_env = profile.active_keywords_env()
    has_kw = bool(re.search(rf"\\begin\{{(?:IEEEkeywords|{re.escape(kw_env)})}}[\s\S]+?\\end\{{(?:IEEEkeywords|{re.escape(kw_env)})}}", latex))

    missing_core: List[str] = []
    if not has_title:
        missing_core.append("Title")
    if not has_author:
        missing_core.append("Author Block")
    if not has_abs:
        missing_core.append("Abstract")
    if profile.requires_keywords and not has_kw:
        missing_core.append("Index Terms")

    if missing_core:
        items.append(
            ValidationCheckItem(
                name="core_frontmatter_present",
                category="headings",
                status=CheckStatus.FAIL,
                message=f"Missing mandatory IEEE frontmatter elements: {', '.join(missing_core)}.",
            )
        )
    else:
        items.append(
            ValidationCheckItem(
                name="core_frontmatter_present",
                category="headings",
                status=CheckStatus.PASS,
                message="Verified Title, Author, Abstract, and IEEE Index Terms structure.",
            )
        )

    sec_titles = re.findall(r"\\section\*?\{([^}]+)\}", latex)
    sub_titles = re.findall(r"\\subsection\*?\{([^}]+)\}", latex)
    manual_fake_headings = re.findall(
        r"\\(?:textbf|Large|large)\{(?:[IVXLCDM]+|\d+)\.\s+[A-Z][^}]+\}",
        latex,
    )
    numbered_sec_errors = [
        t for t in sec_titles if re.match(r"^(?:[IVXLCDM]+\.|[0-9]+\.)\s+", t.strip())
    ]

    if not sec_titles:
        items.append(
            ValidationCheckItem(
                name="section_hierarchy",
                category="headings",
                status=CheckStatus.FAIL,
                message="No standard \\section{...} commands found.",
            )
        )
    elif manual_fake_headings or numbered_sec_errors:
        issues: List[str] = []
        if manual_fake_headings:
            issues.append(f"Manual styled headings instead of \\section: {manual_fake_headings[:3]}")
        if numbered_sec_errors:
            issues.append(f"Hardcoded prefixes inside \\section{{}}: {numbered_sec_errors[:3]}")
        items.append(
            ValidationCheckItem(
                name="section_hierarchy",
                category="headings",
                status=CheckStatus.FAIL,
                message="; ".join(issues),
            )
        )
    else:
        items.append(
            ValidationCheckItem(
                name="section_hierarchy",
                category="headings",
                status=CheckStatus.PASS,
                message=f"Verified {len(sec_titles)} IEEE \\section commands and {len(sub_titles)} subsections without hardcoded prefixes.",
                details={"sections": sec_titles},
            )
        )
    return items
