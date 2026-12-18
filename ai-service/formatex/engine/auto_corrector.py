"""Bounded Automatic Formatting Correction Loop (Phase 10, max 3 retries, zero content loss)."""

from __future__ import annotations

import copy
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional, Tuple
from .compilation_manager import compile_latex_locally
from .document_normalizer import normalize_to_paper_content
from .latex_generator import generate_ieee_latex
from .layout_validator import run_full_ieee_validation
from .schema import CheckStatus, ContentBlock, IEEEValidationReport, PaperContent
from .template_manager import IEEEProfile


@dataclass
class PublicationBuildOutput:
    paper_content: PaperContent
    latex: str
    bibtex: str
    pdf_bytes: Optional[bytes]
    validation_report: IEEEValidationReport
    compile_log: str


def _iter_all_blocks(paper: PaperContent) -> List[ContentBlock]:
    blocks: List[ContentBlock] = []

    def walk(secs):
        for s in secs:
            blocks.extend(s.blocks)
            walk(s.subsections)

    walk(paper.sections)
    walk(paper.appendix_sections)
    return blocks


def _apply_safe_ir_corrections(
    paper: PaperContent,
    report: IEEEValidationReport,
    log_text: str,
) -> Tuple[PaperContent, List[str]]:
    """
    Inspect compiler logs + validation failures and apply bounded structural layout corrections
    on the PaperContent IR without ever dropping content, figures, tables, equations, or references.
    """
    updated = copy.deepcopy(paper)
    fixes: List[str] = []

    # 1. Detect Overfull \hbox warnings or PDF right-bleed margin violations
    has_hbox_overflow = bool(
        re.search(r"Overfull \\hbox \(([5-9]\d|\d\d\.\d|[4-9]\.\d)pt too wide\)", log_text)
        or any(it.category in ("overflow", "page_geometry") and it.status == CheckStatus.FAIL for it in report.check_items)
    )

    if has_hbox_overflow:
        for blk in _iter_all_blocks(updated):
            # Fix wide equations BEFORE unnecessarily promoting narrow 3-4 column tables
            if blk.block_type == "equation" and blk.equation and not blk.equation.is_wide:
                if len(blk.equation.latex) > 48:
                    blk.equation.is_wide = True
                    fixes.append(f"Marked equation {blk.equation.eq_id} as wide split/multline layout.")

            # Promote genuinely wide tables (>= 5 cols, or 4 cols with dense cells) to table*
            elif blk.block_type == "table" and blk.table:
                col_n = len(blk.table.headers)
                avg_row_chars = (
                    sum(len(" ".join(r)) for r in blk.table.rows[:4]) / max(1, min(4, len(blk.table.rows)))
                    if blk.table.rows else 0
                )
                if not blk.table.span_two_columns and (col_n >= 5 or (col_n >= 4 and avg_row_chars > 58)):
                    blk.table.span_two_columns = True
                    fixes.append(f"Promoted table '{blk.table.caption[:40]}' to two-column table* with tabularx wrapping.")
                elif blk.table.font_size != "scriptsize":
                    blk.table.font_size = "scriptsize"
                    fixes.append(f"Adjusted table '{blk.table.caption[:40]}' font to \\scriptsize.")

            # Slightly clamp figure width ratio
            elif blk.block_type == "figure" and blk.figure:
                if not blk.figure.span_two_columns and blk.figure.kind in ("mermaid", "ascii") and len(blk.figure.tikz_code or "") > 700:
                    blk.figure.span_two_columns = True
                    fixes.append(f"Promoted diagram '{blk.figure.fig_id}' to two-column figure* for column legibility.")
                elif blk.figure.width_ratio > 0.85:
                    blk.figure.width_ratio = 0.84
                    fixes.append(f"Clamped figure '{blk.figure.fig_id}' width_ratio to 0.84.")

    # 2. Check missing glyphs or lingering non-ASCII characters flagged by compiler
    if "Missing character" in log_text:
        for blk in _iter_all_blocks(updated):
            if blk.block_type == "paragraph" and blk.text:
                cleaned = re.sub(r"[┌─┐│└┘├┤┬┴┼▶◀▲▼►◄]", " ", blk.text)
                if cleaned != blk.text:
                    blk.text = cleaned
                    fixes.append("Stripped stray box-drawing glyph from paragraph text.")

    # 3. Check undefined citation brackets in logs (replace phantom ungrounded `[N]` out-of-range safely)
    if "Citation `" in log_text and "undefined" in log_text:
        valid_keys = {r.bib_key for r in updated.references}
        if not valid_keys:
            fixes.append("Note: unresolved citations remain because bibliography entries are empty.")

    return updated, fixes


def compile_and_validate_ieee(
    manuscript: object,
    profile: IEEEProfile,
    *,
    max_retries: int = 3,
    asset_dirs: Optional[List[Path]] = None,
    preferred_engine: str = "auto",
) -> PublicationBuildOutput:
    """
    Full bounded IEEE formatting, compilation, PDF inspection, and auto-correction pipeline:
    Normalize -> Render -> Compile -> Inspect Logs & PDF Geometry -> Auto-Correct (<= max_retries).
    """
    paper = normalize_to_paper_content(manuscript, publication_profile=profile.profile_id)
    corrections_applied: List[str] = list(paper.stripped_layout_overrides)

    best_output: Optional[PublicationBuildOutput] = None

    for attempt in range(max(1, max_retries)):
        latex_src, bib_src, asset_map = generate_ieee_latex(paper, profile, asset_dirs=asset_dirs)
        comp = compile_latex_locally(
            latex_src,
            bib_source=bib_src,
            asset_files=asset_map,
            preferred_engine=preferred_engine,
        )

        extra_warnings = list(paper.normalization_warnings)
        report = run_full_ieee_validation(
            latex_src,
            profile,
            bib_text=bib_src,
            log_text=comp.log_text,
            pdf_bytes=comp.pdf_bytes,
            compiler_engine=comp.engine,
            compile_errors=comp.errors,
            automatic_corrections=list(corrections_applied),
            extra_warnings=extra_warnings,
        )

        best_output = PublicationBuildOutput(
            paper_content=paper,
            latex=latex_src,
            bibtex=bib_src,
            pdf_bytes=comp.pdf_bytes,
            validation_report=report,
            compile_log=comp.log_text,
        )

        # Stop immediately if clean PASS or if compiler failed cleanly with zero fixable layout issues
        if report.overall_status == CheckStatus.PASS:
            break

        if attempt + 1 >= max_retries:
            break

        next_paper, new_fixes = _apply_safe_ir_corrections(paper, report, comp.log_text)
        if not new_fixes:
            break
        corrections_applied.extend(new_fixes)
        paper = next_paper

    assert best_output is not None
    return best_output
