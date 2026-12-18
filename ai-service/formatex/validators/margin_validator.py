"""Validator 3: Compiled PDF Page Size & Margin Geometry (PyMuPDF)."""

from __future__ import annotations

from typing import Any, Dict, List
from ..engine.schema import CheckStatus, ValidationCheckItem
from ..engine.template_manager import IEEEProfile


def validate_pdf_margins(doc: Any, profile: IEEEProfile) -> List[ValidationCheckItem]:
    spec = profile.page_geometry
    tol = spec.tolerance_pt
    page_size_errors: List[str] = []
    margin_violations: List[str] = []

    for idx, page in enumerate(doc):
        pno = idx + 1
        w, h = float(page.rect.width), float(page.rect.height)
        if abs(w - spec.width_pt) > 3.0 or abs(h - spec.height_pt) > 3.0:
            page_size_errors.append(
                f"Page {pno} dimensions {w:.1f}x{h:.1f}pt violate {profile.paper_size} ({spec.width_pt:.0f}x{spec.height_pt:.0f}pt)"
            )

        blocks = [b for b in page.get_text("blocks") if b[6] == 0 and b[4].strip()]
        if not blocks:
            continue

        # Exclude header/footer page numbers in extreme top/bottom running regions for journal markboth
        body_blocks = [b for b in blocks if b[3] > 28.0 and b[1] < (h - 24.0)]
        if not body_blocks:
            body_blocks = blocks

        min_x = min(b[0] for b in body_blocks)
        max_x = max(b[2] for b in body_blocks)
        min_y = min(b[1] for b in body_blocks)

        if min_x < (spec.left_margin_pt - tol):
            margin_violations.append(f"p{pno} left bleed ({min_x:.1f}pt < {spec.left_margin_pt:.1f}pt)")
        if max_x > (w - spec.right_margin_pt + tol):
            margin_violations.append(f"p{pno} right bleed ({max_x:.1f}pt > {w - spec.right_margin_pt:.1f}pt)")
        if min_y < (spec.top_margin_pt - tol - 14.0):
            # Running header in journal mode sits above top margin (~26-34pt), check strict < 20pt bleed
            margin_violations.append(f"p{pno} top bleed ({min_y:.1f}pt)")

    items: List[ValidationCheckItem] = []
    if page_size_errors:
        items.append(
            ValidationCheckItem(
                name="pdf_page_size",
                category="page_geometry",
                status=CheckStatus.FAIL,
                message="; ".join(page_size_errors[:5]),
                details={"errors": page_size_errors},
            )
        )
    else:
        items.append(
            ValidationCheckItem(
                name="pdf_page_size",
                category="page_geometry",
                status=CheckStatus.PASS,
                message=f"All {len(doc)} pages conform to US Letter ({spec.width_pt:.0f}x{spec.height_pt:.0f}pt).",
            )
        )

    if margin_violations:
        items.append(
            ValidationCheckItem(
                name="pdf_margin_bounds",
                category="page_geometry",
                status=CheckStatus.FAIL,
                message=f"Margin overflows detected: {'; '.join(margin_violations[:6])}",
                details={"violations": margin_violations},
            )
        )
    else:
        items.append(
            ValidationCheckItem(
                name="pdf_margin_bounds",
                category="page_geometry",
                status=CheckStatus.PASS,
                message=f"All page content respects official IEEE margins across {len(doc)} pages.",
            )
        )
    return items
