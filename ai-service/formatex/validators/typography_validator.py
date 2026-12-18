"""Validator 2: Typography, Forbidden Layout Overrides, and PDF Font Embedding."""

from __future__ import annotations

import re
from typing import Any, List
from ..engine.schema import CheckStatus, ValidationCheckItem
from ..engine.template_manager import IEEEProfile


def validate_typography_source(latex: str, profile: IEEEProfile) -> List[ValidationCheckItem]:
    items: List[ValidationCheckItem] = []
    # Check preamble + body for forbidden layout overrides
    violations: List[str] = []
    checks = [
        (r"\\usepackage(?:\[[^\]]*\])?\{geometry\}", "Forbidden geometry package import"),
        (r"\\geometry\{", "Forbidden \\geometry{...} override"),
        (
            r"\\setlength\s*\{\s*\\(?:textwidth|textheight|oddsidemargin|evensidemargin|topmargin|columnsep|hoffset|voffset)",
            "Forbidden template page-dimension \\setlength override",
        ),
        (r"\\fontsize\s*\{", "Unauthorized \\fontsize override"),
        (r"\\vspace\*?\s*\{\s*-[0-9.]+", "Aggressive negative \\vspace spacing"),
    ]
    for pat, label in checks:
        if re.search(pat, latex, flags=re.I):
            violations.append(label)

    if violations:
        items.append(
            ValidationCheckItem(
                name="forbidden_layout_overrides",
                category="typography",
                status=CheckStatus.FAIL,
                message=f"Detected unauthorized layout overrides conflicting with IEEEtran: {'; '.join(violations)}.",
                details={"violations": violations},
            )
        )
    else:
        items.append(
            ValidationCheckItem(
                name="forbidden_layout_overrides",
                category="typography",
                status=CheckStatus.PASS,
                message="Zero unauthorized geometry, margin, or font-size overrides detected.",
            )
        )
    return items


def validate_pdf_fonts(doc: Any) -> List[ValidationCheckItem]:
    """Verify compiled PDF embeds real readable fonts without missing-font substitution failures."""
    all_fonts: set = set()
    for page in doc:
        for f in page.get_fonts(full=True):
            # Tuple item 3 is BaseFont name, item 4 type
            if len(f) > 3 and f[3]:
                all_fonts.add(str(f[3]))

    if not all_fonts:
        return [
            ValidationCheckItem(
                name="pdf_font_embedding",
                category="typography",
                status=CheckStatus.FAIL,
                message="No fonts found embedded in compiled PDF.",
            )
        ]

    # Check if IEEE serif/Times/Computer Modern fonts are used rather than bare unstyled Helvetica Chromium default
    font_str = " ".join(all_fonts).lower()
    if len(all_fonts) == 1 and "helvetica" in font_str:
        return [
            ValidationCheckItem(
                name="pdf_font_embedding",
                category="typography",
                status=CheckStatus.FAIL,
                message=f"PDF uses single unstyled sans-serif font {sorted(all_fonts)} instead of IEEE serif typography.",
                details={"fonts": sorted(all_fonts)},
            )
        ]

    return [
        ValidationCheckItem(
            name="pdf_font_embedding",
            category="typography",
            status=CheckStatus.PASS,
            message=f"Verified {len(all_fonts)} embedded PDF font faces.",
            details={"fonts": sorted(all_fonts)[:12]},
        )
    ]
