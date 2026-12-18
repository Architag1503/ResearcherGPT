"""Combined LaTeX Source + Log + PDF Validation Orchestrator."""

from __future__ import annotations

from typing import List, Optional
from .pdf_validator import validate_compiled_pdf
from .schema import CheckStatus, IEEEValidationReport, ValidationCheckItem
from .template_manager import IEEEProfile
from .validation_report import build_validation_report
from ..validators.document_class_validator import validate_document_class
from ..validators.equation_validator import validate_equations
from ..validators.figure_validator import validate_figures
from ..validators.overflow_validator import validate_latex_logs
from ..validators.reference_validator import validate_references
from ..validators.section_validator import validate_sections
from ..validators.table_validator import validate_tables
from ..validators.typography_validator import validate_typography_source


def run_full_ieee_validation(
    latex: str,
    profile: IEEEProfile,
    *,
    bib_text: str = "",
    log_text: str = "",
    pdf_bytes: Optional[bytes] = None,
    compiler_engine: str = "none",
    compile_errors: Optional[List[str]] = None,
    automatic_corrections: Optional[List[str]] = None,
    extra_warnings: Optional[List[str]] = None,
) -> IEEEValidationReport:
    """
    Execute pre-compile structural/typography checks, log diagnostics (if compiled),
    and post-compile PDF layout inspection (if pdf_bytes provided).
    Never falsely emits PASS for checks not executed.
    """
    items: List[ValidationCheckItem] = []

    # 1. Source-level deterministic checks
    items.extend(validate_document_class(latex, profile))
    items.extend(validate_typography_source(latex, profile))
    items.extend(validate_sections(latex, profile))
    items.extend(validate_tables(latex))
    items.extend(validate_equations(latex))

    # Avoid duplicating figure/reference source checks if PDF inspection runs them with PDF context
    pdf_ok = pdf_bytes is not None and len(pdf_bytes) > 0
    if not pdf_ok:
        items.extend(validate_figures(latex, pdf_doc=None))
        items.extend(validate_references(latex, bib_text=bib_text, pdf_doc=None))

    # 2. Compiler log diagnostics
    if log_text:
        items.extend(validate_latex_logs(log_text))

    # 3. Post-compilation PDF geometry checks
    if pdf_ok:
        items.extend(validate_compiled_pdf(pdf_bytes, latex, bib_text, profile))

    errors: List[str] = list(compile_errors or [])
    warnings: List[str] = list(extra_warnings or [])

    for it in items:
        if it.status == CheckStatus.FAIL:
            errors.append(f"[{it.category}] {it.message}")
        elif it.status == CheckStatus.WARNING:
            warnings.append(f"[{it.category}] {it.message}")

    return build_validation_report(
        profile=profile,
        check_items=items,
        compiler_engine=compiler_engine,
        compiled_ok=bool(pdf_ok and not compile_errors),
        pdf_inspected=pdf_ok,
        unresolved_warnings=warnings,
        errors=errors,
        automatic_corrections=automatic_corrections,
    )
