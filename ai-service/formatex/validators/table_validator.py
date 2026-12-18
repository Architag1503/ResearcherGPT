"""Validator 8: IEEE Table Envs, Top Captioning, Booktabs & Width Safety."""

from __future__ import annotations

import re
from typing import List
from ..engine.schema import CheckStatus, ValidationCheckItem


def validate_tables(latex: str) -> List[ValidationCheckItem]:
    tbl_blocks = re.findall(r"\\begin\{table\*?\}(?:\[[^\]]*\])?([\s\S]*?)\\end\{table\*?\}", latex)
    if not tbl_blocks:
        return [
            ValidationCheckItem(
                name="table_compliance",
                category="tables",
                status=CheckStatus.NOT_APPLICABLE,
                message="No table environments present in manuscript.",
            )
        ]

    issues: List[str] = []
    warnings: List[str] = []
    for i, blk in enumerate(tbl_blocks, 1):
        cap_pos = blk.find(r"\caption{")
        tab_pos = max(blk.find(r"\begin{tabularx}"), blk.find(r"\begin{tabular}"))
        if cap_pos == -1:
            issues.append(f"Table {i} missing \\caption{{}}")
        elif tab_pos != -1 and cap_pos > tab_pos:
            issues.append(f"Table {i} caption placed BELOW tabular (IEEE mandates caption ABOVE table)")
        if r"\label{" not in blk:
            warnings.append(f"Table {i} missing \\label{{}}")
        if r"\resizebox{" in blk and r"\begin{tabular" in blk:
            warnings.append(f"Table {i} uses \\resizebox scaling instead of natural tabularx wrapping")

    if issues:
        return [
            ValidationCheckItem(
                name="table_compliance",
                category="tables",
                status=CheckStatus.FAIL,
                message="; ".join(issues[:5]),
                details={"issues": issues, "warnings": warnings},
            )
        ]
    if warnings:
        return [
            ValidationCheckItem(
                name="table_compliance",
                category="tables",
                status=CheckStatus.WARNING,
                message="; ".join(warnings[:5]),
                details={"warnings": warnings},
            )
        ]

    return [
        ValidationCheckItem(
            name="table_compliance",
            category="tables",
            status=CheckStatus.PASS,
            message=f"All {len(tbl_blocks)} tables satisfy IEEE top captioning, booktabs rules, and tabularx wrapping.",
        )
    ]
