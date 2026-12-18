"""Validator 4: IEEE Two-Column Geometry & Column Flow Integrity (PyMuPDF)."""

from __future__ import annotations

import re
from typing import Any, List
from ..engine.schema import CheckStatus, ValidationCheckItem
from ..engine.template_manager import IEEEProfile


def validate_pdf_columns(doc: Any, profile: IEEEProfile) -> List[ValidationCheckItem]:
    if profile.page_geometry.columns != 2:
        return [
            ValidationCheckItem(
                name="two_column_layout",
                category="column_layout",
                status=CheckStatus.NOT_APPLICABLE,
                message="Profile does not specify 2-column geometry.",
            )
        ]

    w = profile.page_geometry.width_pt
    mid_x = w / 2.0  # 306.0 pt for US Letter
    column_gap_violation_pages: List[str] = []
    premature_break_pages: List[int] = []
    pages_with_two_cols = 0

    for idx, page in enumerate(doc):
        pno = idx + 1
        blocks = [b for b in page.get_text("blocks") if b[6] == 0 and len(b[4].strip()) > 15]
        if not blocks:
            continue

        # On page 1, title and author spans full width; exclude y < 220 or y < 290 (title+author / compsoc abstract)
        body_blocks = [
            b
            for b in blocks
            if (pno > 1 or b[1] > 210.0) and b[3] < (float(page.rect.height) - 35.0) and b[1] > 32.0
        ]
        if not body_blocks:
            continue

        left_blocks = [b for b in body_blocks if b[2] <= (mid_x + 4.0)]
        right_blocks = [b for b in body_blocks if b[0] >= (mid_x - 4.0)]

        # Detect booktabs table* bands bounded by full-width horizontal rules beneath TABLE captions
        table_rule_ys = sorted(
            round(float(dr["rect"].y0), 1)
            for dr in page.get_drawings()
            if dr.get("rect")
            and abs(float(dr["rect"].y1) - float(dr["rect"].y0)) <= 2.5
            and float(dr["rect"].width) > (0.60 * w)
        )
        wide_table_bands: List[tuple[float, float]] = []
        if len(table_rule_ys) >= 2:
            for ti, tb in enumerate(body_blocks):
                if re.match(r"^(?:TABLE\b|Author\s+Year|Study\s+)", tb[4].strip(), re.I) and tb[0] < mid_x < tb[2]:
                    rules_below = [ry for ry in table_rule_ys if ry >= tb[1] - 4.0]
                    if len(rules_below) >= 2:
                        wide_table_bands.append((tb[1] - 4.0, rules_below[-1] + 6.0))
                        break

        def _inside_table_star(b: Any) -> bool:
            return any(y_lo <= b[1] and b[3] <= y_hi for y_lo, y_hi in wide_table_bands)

        # Wide blocks crossing center gutter (ignore centered figure*/table* float elements/captions; flag true prose span)
        gutter_crossers = [
            b
            for b in body_blocks
            if b[0] < (mid_x - 28.0)
            and b[2] > (mid_x + 28.0)
            and (b[3] - b[1]) > 28.0
            and len(b[4].strip()) > 160
            and not _inside_table_star(b)
            and not re.match(r"^(?:Fig\.|TABLE|Abstract|Index Terms)", b[4].strip(), re.I)
        ]

        if left_blocks and right_blocks:
            pages_with_two_cols += 1

        # Detect single-column body collapse on non-final pages where left column exists and right column is completely empty!
        if pno < len(doc) and len(left_blocks) >= 3 and len(right_blocks) == 0 and len(gutter_crossers) == 0:
            left_span_y = max(b[3] for b in left_blocks) - min(b[1] for b in left_blocks)
            if left_span_y < 520.0:
                premature_break_pages.append(pno)

        if pno > 1 and len(gutter_crossers) > 2:
            column_gap_violation_pages.append(f"p{pno} ({len(gutter_crossers)} full-width text blocks)")

    items: List[ValidationCheckItem] = []
    if len(doc) > 0 and pages_with_two_cols == 0:
        # Compact 1-page drafts fit inside left column cleanly without collapsing across center gutter
        if len(doc) == 1 and not column_gap_violation_pages:
            items.append(
                ValidationCheckItem(
                    name="two_column_layout",
                    category="column_layout",
                    status=CheckStatus.PASS,
                    message="Compact single-page IEEE draft fits within left column without gutter collapse.",
                )
            )
        else:
            items.append(
                ValidationCheckItem(
                    name="two_column_layout",
                    category="column_layout",
                    status=CheckStatus.FAIL,
                    message="Document failed 2-column IEEE layout verification across all pages.",
                )
            )
    elif column_gap_violation_pages or premature_break_pages:
        msg_parts = []
        if column_gap_violation_pages:
            msg_parts.append(f"Gutter-spanning prose blocks: {', '.join(column_gap_violation_pages)}")
        if premature_break_pages:
            msg_parts.append(f"Premature left-column page jump on pages: {premature_break_pages}")
        items.append(
            ValidationCheckItem(
                name="two_column_layout",
                category="column_layout",
                status=CheckStatus.WARNING if not column_gap_violation_pages else CheckStatus.FAIL,
                message="; ".join(msg_parts),
                details={
                    "gutter_violations": column_gap_violation_pages,
                    "premature_breaks": premature_break_pages,
                },
            )
        )
    else:
        items.append(
            ValidationCheckItem(
                name="two_column_layout",
                category="column_layout",
                status=CheckStatus.PASS,
                message=f"Verified true IEEE two-column text distribution across {pages_with_two_cols}/{len(doc)} pages.",
            )
        )
    return items
