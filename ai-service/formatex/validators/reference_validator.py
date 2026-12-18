"""Validator 6: IEEEtran Bibliography, BibTeX Integrity & Citation Resolution."""

from __future__ import annotations

import re
from typing import Any, List, Optional, Set
from ..engine.schema import CheckStatus, ValidationCheckItem


def validate_references(
    latex: str,
    bib_text: str = "",
    pdf_doc: Optional[Any] = None,
) -> List[ValidationCheckItem]:
    items: List[ValidationCheckItem] = []

    # Extract defined bibliography keys
    defined_keys: Set[str] = set()
    if bib_text:
        defined_keys.update(re.findall(r"@\w+\{([^,\s]+)\s*,", bib_text))
    defined_keys.update(re.findall(r"\\bibitem\{([^}]+)\}", latex))

    has_bibtex_flow = (r"\bibliographystyle{IEEEtran}" in latex and r"\bibliography{" in latex)
    has_manual_bib = (r"\begin{thebibliography}" in latex)

    if not has_bibtex_flow and not has_manual_bib:
        items.append(
            ValidationCheckItem(
                name="bibliography_style_configured",
                category="bibliography",
                status=CheckStatus.WARNING if not defined_keys else CheckStatus.FAIL,
                message=(
                    "No bibliography records included yet; add references for IEEEtran citation formatting."
                    if not defined_keys
                    else "Missing \\bibliographystyle{IEEEtran}\\bibliography{...} or valid IEEE bibliography environment."
                ),
            )
        )
    elif has_bibtex_flow:
        items.append(
            ValidationCheckItem(
                name="bibliography_style_configured",
                category="bibliography",
                status=CheckStatus.PASS,
                message="Verified official \\bibliographystyle{IEEEtran} BibTeX workflow.",
            )
        )
    else:
        items.append(
            ValidationCheckItem(
                name="bibliography_style_configured",
                category="bibliography",
                status=CheckStatus.WARNING,
                message="Document uses manual thebibliography instead of BibTeX IEEEtran.bst.",
            )
        )

    cited_groups = re.findall(r"\\cite\{([^}]+)\}", latex)
    cited_keys = {k.strip() for grp in cited_groups for k in grp.split(",") if k.strip()}

    missing_defs = sorted(cited_keys - defined_keys) if cited_keys else []
    uncited_defs = sorted(defined_keys - cited_keys) if (defined_keys and r"\nocite{*}" not in latex) else []

    # Check if prose still contains raw unresolved `[1]` numeric literals rather than \cite{} (excluding math intervals/diagrams)
    body_only = re.sub(r"\\begin\{thebibliography\}[\s\S]*$", "", latex)
    body_only = re.sub(r"\\begin\{(?:equation\*?|align\*?|tikzpicture|algorithmic)\}[\s\S]*?\\end\{(?:equation\*?|align\*?|tikzpicture|algorithmic)\}", " ", body_only)
    body_only = re.sub(r"\$\$[\s\S]*?\$\$|\$[^\$\n]+?\$", " ", body_only)
    raw_literal_cites = re.findall(r"(?<![\[\\])\s\[([1-9]\d*(?:\s*(?:[-–—]+|,)\s*[1-9]\d*)*)\](?=\s*[.,;:\s])", body_only)

    # Check compiled PDF text for literal `[?]` or `(?)`
    pdf_unresolved_marks = 0
    if pdf_doc is not None:
        full_pdf_text = "\n".join(page.get_text("text") for page in pdf_doc)
        pdf_unresolved_marks = len(re.findall(r"\[\?\]|\(\?\)|\?\?", full_pdf_text))

    if missing_defs or pdf_unresolved_marks > 0:
        items.append(
            ValidationCheckItem(
                name="citation_linkage",
                category="citations",
                status=CheckStatus.FAIL,
                message=(
                    f"Unresolved citations detected (missing_bib_keys={missing_defs}, pdf_question_marks={pdf_unresolved_marks})."
                ),
                details={"missing_keys": missing_defs, "pdf_question_marks": pdf_unresolved_marks},
            )
        )
    elif raw_literal_cites or uncited_defs:
        msg_parts = []
        if raw_literal_cites:
            msg_parts.append(f"Unlinked numeric literal brackets remaining in text: {raw_literal_cites[:5]}")
        if uncited_defs:
            msg_parts.append(f"{len(uncited_defs)} uncited bibliography entries present")
        items.append(
            ValidationCheckItem(
                name="citation_linkage",
                category="citations",
                status=CheckStatus.WARNING,
                message="; ".join(msg_parts),
                details={"raw_literal_cites": raw_literal_cites, "uncited_keys": uncited_defs},
            )
        )
    elif not defined_keys:
        items.append(
            ValidationCheckItem(
                name="citation_linkage",
                category="citations",
                status=CheckStatus.WARNING,
                message="No bibliography entries supplied in manuscript.",
            )
        )
    else:
        items.append(
            ValidationCheckItem(
                name="citation_linkage",
                category="citations",
                status=CheckStatus.PASS,
                message=f"All {len(cited_keys)} cited references resolve cleanly to verified BibTeX keys.",
                details={"cited_count": len(cited_keys), "bib_count": len(defined_keys)},
            )
        )

    return items
