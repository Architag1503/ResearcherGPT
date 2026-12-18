"""Post-Compilation PDF Geometry, Font, Margin, Column & Visual Integrity Validator."""

from __future__ import annotations

import io
from typing import List
import fitz
from .schema import CheckStatus, ValidationCheckItem
from .template_manager import IEEEProfile
from ..validators.column_validator import validate_pdf_columns
from ..validators.figure_validator import validate_figures
from ..validators.margin_validator import validate_pdf_margins
from ..validators.overflow_validator import validate_pdf_overflow_and_blanks
from ..validators.reference_validator import validate_references
from ..validators.typography_validator import validate_pdf_fonts


def validate_compiled_pdf(
    pdf_bytes: bytes,
    latex: str,
    bib_text: str,
    profile: IEEEProfile,
) -> List[ValidationCheckItem]:
    """Open compiled PDF via PyMuPDF + pdfplumber and execute complete IEEE layout verification."""
    items: List[ValidationCheckItem] = []
    try:
        doc = fitz.open(stream=pdf_bytes, filetype="pdf")
    except Exception as exc:
        return [
            ValidationCheckItem(
                name="pdf_readable",
                category="page_geometry",
                status=CheckStatus.FAIL,
                message=f"Compiled PDF could not be opened: {exc}",
            )
        ]

    if len(doc) == 0:
        doc.close()
        return [
            ValidationCheckItem(
                name="pdf_readable",
                category="page_geometry",
                status=CheckStatus.FAIL,
                message="Compiled PDF contains 0 pages.",
            )
        ]

    try:
        items.extend(validate_pdf_fonts(doc))
        items.extend(validate_pdf_margins(doc, profile))
        items.extend(validate_pdf_columns(doc, profile))
        items.extend(validate_figures(latex, pdf_doc=doc))
        items.extend(validate_references(latex, bib_text=bib_text, pdf_doc=doc))
        items.extend(validate_pdf_overflow_and_blanks(doc, profile))

        # Cross-verify text extraction integrity via pdfplumber if available
        try:
            import pdfplumber

            with pdfplumber.open(io.BytesIO(pdf_bytes)) as plum:
                empty_extract_pages = [
                    i + 1 for i, p in enumerate(plum.pages) if not (p.extract_text() or "").strip() and len(p.images) == 0
                ]
                if empty_extract_pages:
                    items.append(
                        ValidationCheckItem(
                            name="pdf_text_stream_integrity",
                            category="overflow",
                            status=CheckStatus.FAIL,
                            message=f"pdfplumber detected unreadable/empty pages: {empty_extract_pages}",
                        )
                    )
                else:
                    items.append(
                        ValidationCheckItem(
                            name="pdf_text_stream_integrity",
                            category="overflow",
                            status=CheckStatus.PASS,
                            message=f"pdfplumber verified extractable glyph streams on all {len(plum.pages)} pages.",
                        )
                    )
        except Exception:
            pass
    finally:
        doc.close()

    return items
