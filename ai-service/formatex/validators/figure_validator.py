"""Validator 7: IEEE Figure Envs, Caption Placement & Bounds."""

from __future__ import annotations

import re
from typing import Any, List, Optional
from ..engine.schema import CheckStatus, ValidationCheckItem


def validate_figures(latex: str, pdf_doc: Optional[Any] = None) -> List[ValidationCheckItem]:
    fig_blocks = re.findall(r"\\begin\{figure\*?\}(?:\[[^\]]*\])?([\s\S]*?)\\end\{figure\*?\}", latex)
    if not fig_blocks:
        return [
            ValidationCheckItem(
                name="figure_compliance",
                category="figures",
                status=CheckStatus.NOT_APPLICABLE,
                message="No figure environments present in manuscript.",
            )
        ]

    issues: List[str] = []
    for i, blk in enumerate(fig_blocks, 1):
        cap_pos = blk.find(r"\caption{")
        if cap_pos == -1:
            issues.append(f"Figure {i} missing \\caption{{}}")
        else:
            gfx_pos = max(blk.find(r"\includegraphics"), blk.find(r"\begin{tikzpicture}"), blk.find(r"\resizebox"))
            if gfx_pos != -1 and cap_pos < gfx_pos:
                issues.append(f"Figure {i} places caption ABOVE graphic (IEEE requires bottom caption)")
        if r"\label{" not in blk:
            issues.append(f"Figure {i} missing \\label{{}}")
        # Detect unsafe hard width > 1.02\textwidth / \columnwidth
        w_m = re.search(r"width=([0-9.]+)\\(columnwidth|linewidth|textwidth)", blk)
        if w_m and float(w_m.group(1)) > 1.0:
            issues.append(f"Figure {i} width {w_m.group(1)}\\{w_m.group(2)} exceeds column boundary")

    if pdf_doc is not None:
        for pno, page in enumerate(pdf_doc, 1):
            pw = float(page.rect.width)
            for img in page.get_image_info(xrefs=True):
                bbox = img.get("bbox")
                if bbox and (bbox[0] < 36.0 or bbox[2] > pw - 36.0):
                    issues.append(f"Page {pno} raster image bbox [{bbox[0]:.1f}..{bbox[2]:.1f}] clips outside IEEE margins")

    if issues:
        return [
            ValidationCheckItem(
                name="figure_compliance",
                category="figures",
                status=CheckStatus.FAIL,
                message="; ".join(issues[:5]),
                details={"issues": issues},
            )
        ]

    return [
        ValidationCheckItem(
            name="figure_compliance",
            category="figures",
            status=CheckStatus.PASS,
            message=f"All {len(fig_blocks)} figures satisfy bottom captioning, labeling, and IEEE column width bounds.",
        )
    ]
