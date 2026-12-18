"""Validator 10: Compiler Log Diagnostics & PDF Bounding-Box Overflow / Overlap / Blank-Page Checker."""

from __future__ import annotations

import re
from typing import Any, Dict, List
from ..engine.schema import CheckStatus, ValidationCheckItem
from ..engine.template_manager import IEEEProfile


def validate_latex_logs(log_text: str) -> List[ValidationCheckItem]:
    """Inspect Tectonic / pdflatex log output for overfull hboxes, missing glyphs, or unresolved references."""
    if not log_text.strip():
        return [
            ValidationCheckItem(
                name="compiler_log_diagnostics",
                category="overflow",
                status=CheckStatus.NOT_APPLICABLE,
                message="Compiler diagnostics log unavailable.",
            )
        ]

    overfull_hbox = re.findall(r"Overfull \\hbox \(([0-9.]+)pt too wide\).*", log_text)
    significant_overfull = [float(x) for x in overfull_hbox if float(x) > 4.0]
    severe_overfull = [float(x) for x in overfull_hbox if float(x) > 12.0]
    overfull_vbox = re.findall(r"Overfull \\vbox \(([0-9.]+)pt too high\).*", log_text)
    undef_cites = re.findall(r"(?:Warning|LaTeX Warning): Citation [`']([^'`]+)['`] .* undefined", log_text)
    undef_refs = re.findall(r"(?:Warning|LaTeX Warning): Reference [`']([^'`]+)['`] .* undefined", log_text)
    missing_chars = re.findall(r"Missing character:.*", log_text)
    fatal_errors = re.findall(r"^! .*", log_text, flags=re.M)

    items: List[ValidationCheckItem] = []
    if fatal_errors or severe_overfull or missing_chars or undef_cites:
        reasons = []
        if fatal_errors:
            reasons.append(f"LaTeX errors: {fatal_errors[:3]}")
        if severe_overfull:
            reasons.append(f"{len(severe_overfull)} severe Overfull \\hbox (>12pt, max={max(severe_overfull):.1f}pt)")
        if undef_cites:
            reasons.append(f"Undefined citations: {sorted(set(undef_cites))}")
        if missing_chars:
            reasons.append(f"{len(missing_chars)} missing glyph warnings")
        items.append(
            ValidationCheckItem(
                name="compiler_log_diagnostics",
                category="overflow",
                status=CheckStatus.FAIL,
                message="; ".join(reasons),
                details={
                    "severe_overfull_pts": severe_overfull,
                    "significant_overfull_pts": significant_overfull,
                    "undefined_citations": sorted(set(undef_cites)),
                    "undefined_refs": sorted(set(undef_refs)),
                    "missing_glyphs": missing_chars[:5],
                    "fatal_errors": fatal_errors[:5],
                },
            )
        )
    elif significant_overfull or overfull_vbox or undef_refs:
        items.append(
            ValidationCheckItem(
                name="compiler_log_diagnostics",
                category="overflow",
                status=CheckStatus.WARNING,
                message=(
                    f"Minor LaTeX layout warnings: {len(significant_overfull)} Overfull \\hbox (4..12pt), "
                    f"{len(overfull_vbox)} Overfull \\vbox, {len(undef_refs)} undefined refs."
                ),
                details={
                    "significant_overfull_pts": significant_overfull,
                    "overfull_vbox_pts": overfull_vbox,
                    "undefined_refs": undef_refs,
                },
            )
        )
    else:
        items.append(
            ValidationCheckItem(
                name="compiler_log_diagnostics",
                category="overflow",
                status=CheckStatus.PASS,
                message="Zero severe Overfull hbox/vbox warnings, undefined citations, or missing glyphs in compiler logs.",
            )
        )
    return items


def validate_pdf_overflow_and_blanks(doc: Any, profile: IEEEProfile) -> List[ValidationCheckItem]:
    """Check rendered PDF geometry using PyMuPDF for overlapping text blocks, outside-page text, and blank pages."""
    spec = profile.page_geometry
    blank_pages: List[int] = []
    outside_bounds: List[str] = []
    overlapping_blocks: List[str] = []

    for idx, page in enumerate(doc):
        pno = idx + 1
        w, h = float(page.rect.width), float(page.rect.height)
        blocks = [b for b in page.get_text("blocks") if b[6] == 0 and b[4].strip()]
        imgs = page.get_image_info(xrefs=False)
        drawings = page.get_drawings()

        word_count = sum(len(b[4].split()) for b in blocks)
        if word_count < 8 and not imgs and len(drawings) < 3:
            blank_pages.append(pno)

        for b in blocks:
            x0, y0, x1, y1 = b[:4]
            if x0 < 0 or y0 < 0 or x1 > w + 1.0 or y1 > h + 1.0:
                outside_bounds.append(f"p{pno}:[{x0:.1f},{y0:.1f},{x1:.1f},{y1:.1f}]")

        # Span-level physical collision check using baseline separation + horizontal bbox overlap
        # Avoids false positives on tight IEEE leading (e.g. 24pt title) or tall math operators (CMEX \sum/\int)
        dict_data = page.get_text("dict")
        text_spans = []
        for blk in dict_data.get("blocks", []):
            if blk.get("type", 0) != 0:
                continue
            for ln in blk.get("lines", []):
                for sp in ln.get("spans", []):
                    stxt = (sp.get("text") or "").strip()
                    font_name = (sp.get("font") or "").upper()
                    sz = float(sp.get("size") or 10.0)
                    if not stxt or any(m in font_name for m in ("CMEX", "CMSY")) or sz < 7.2:
                        continue
                    sb = sp.get("bbox")
                    orig = sp.get("origin") or (sb[0], sb[3])
                    if sb:
                        text_spans.append((sb[0], sb[1], sb[2], sb[3], float(orig[1]), sz, stxt))

        for i in range(len(text_spans)):
            ax0, ay0, ax1, ay1, ay_base, asz, atxt = text_spans[i]
            for j in range(i + 1, len(text_spans)):
                bx0, by0, bx1, by1, by_base, bsz, btxt = text_spans[j]
                ix = min(ax1, bx1) - max(ax0, bx0)
                iy = min(ay1, by1) - max(ay0, by0)
                base_diff = abs(ay_base - by_base)
                max_sz = max(asz, bsz)
                if ix > 12.0 and iy > 5.5 and base_diff < (0.60 * max_sz) and len(atxt) > 3 and len(btxt) > 3:
                    overlapping_blocks.append(f"p{pno} overlap ({ix:.1f}x{iy:.1f}pt)")

    issues: List[str] = []
    if blank_pages:
        issues.append(f"Unexpected blank/near-empty pages: {blank_pages}")
    if outside_bounds:
        issues.append(f"Text outside page bounds: {outside_bounds[:4]}")
    if overlapping_blocks:
        issues.append(f"Overlapping text blocks: {overlapping_blocks[:4]}")

    if issues:
        return [
            ValidationCheckItem(
                name="pdf_overflow_overlap_blanks",
                category="overflow",
                status=CheckStatus.FAIL,
                message="; ".join(issues),
                details={
                    "blank_pages": blank_pages,
                    "outside_bounds": outside_bounds,
                    "overlapping_blocks": overlapping_blocks,
                },
            )
        ]

    return [
        ValidationCheckItem(
            name="pdf_overflow_overlap_blanks",
            category="overflow",
            status=CheckStatus.PASS,
            message=f"Verified zero blank pages, zero text clipping, and zero overlapping blocks across {len(doc)} pages.",
        )
    ]
