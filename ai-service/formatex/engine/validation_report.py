"""Structured IEEE validation report assembler enforcing explicit check statuses."""

from __future__ import annotations

from typing import Dict, List, Optional
from .schema import CheckStatus, IEEEValidationReport, ValidationCheckItem
from .template_manager import IEEEProfile, detect_ieeetran_version


REQUIRED_REPORT_CATEGORIES = (
    "document_class",
    "typography",
    "page_geometry",
    "column_layout",
    "headings",
    "citations",
    "bibliography",
    "figures",
    "tables",
    "equations",
    "overflow",
)


def build_validation_report(
    profile: IEEEProfile,
    check_items: List[ValidationCheckItem],
    *,
    compiler_engine: str,
    compiled_ok: bool,
    pdf_inspected: bool,
    unresolved_warnings: Optional[List[str]] = None,
    errors: Optional[List[str]] = None,
    automatic_corrections: Optional[List[str]] = None,
) -> IEEEValidationReport:
    """
    Build an authoritative IEEEValidationReport from individual check items.

    Guarantees:
    - Compilation status is NEVER PASS if compilation did not execute cleanly.
    - PDF validation checks are marked NOT_APPLICABLE / FAIL if PDF was not compiled/inspected.
    - Overall status is FAIL if any item is FAIL or compilation/PDF errors exist; WARNING if warnings exist; else PASS.
    """
    checks_map: Dict[str, CheckStatus] = {cat: CheckStatus.NOT_APPLICABLE for cat in REQUIRED_REPORT_CATEGORIES}
    # Aggregate worst status per category: FAIL > WARNING > PASS > NOT_APPLICABLE
    priority = {
        CheckStatus.FAIL: 4,
        CheckStatus.WARNING: 3,
        CheckStatus.PASS: 2,
        CheckStatus.NOT_APPLICABLE: 1,
    }

    for item in check_items:
        cur = checks_map.get(item.category, CheckStatus.NOT_APPLICABLE)
        if priority[item.status] > priority[cur]:
            checks_map[item.category] = item.status

    warnings_list = list(unresolved_warnings or [])
    errors_list = list(errors or [])
    corrections_list = list(automatic_corrections or [])

    if not pdf_inspected:
        for pdf_cat in ("page_geometry", "column_layout"):
            if checks_map[pdf_cat] == CheckStatus.PASS:
                checks_map[pdf_cat] = CheckStatus.NOT_APPLICABLE

    comp_status = (
        CheckStatus.PASS
        if compiled_ok
        else (CheckStatus.FAIL if compiler_engine != "none" else CheckStatus.NOT_APPLICABLE)
    )
    pdf_status = (
        CheckStatus.NOT_APPLICABLE
        if not pdf_inspected
        else (
            CheckStatus.FAIL
            if any(
                i.status == CheckStatus.FAIL and i.category in ("page_geometry", "column_layout", "overflow")
                for i in check_items
            )
            else (
                CheckStatus.WARNING
                if any(
                    i.status == CheckStatus.WARNING and i.category in ("page_geometry", "column_layout", "overflow")
                    for i in check_items
                )
                else CheckStatus.PASS
            )
        )
    )

    has_fail = bool(errors_list) or comp_status == CheckStatus.FAIL or any(
        s == CheckStatus.FAIL for s in checks_map.values()
    )
    has_warn = bool(warnings_list) or any(s == CheckStatus.WARNING for s in checks_map.values())

    if has_fail:
        overall = CheckStatus.FAIL
    elif not compiled_ok or not pdf_inspected:
        overall = CheckStatus.WARNING
    elif has_warn:
        overall = CheckStatus.WARNING
    else:
        overall = CheckStatus.PASS

    return IEEEValidationReport(
        profile_id=profile.profile_id,
        profile_display_name=profile.display_name,
        template_version=profile.template_version,
        latex_class_version=detect_ieeetran_version(),
        compiler_engine=compiler_engine,
        overall_status=overall,
        compilation_status=comp_status,
        pdf_validation_status=pdf_status,
        checks=checks_map,
        check_items=check_items,
        unresolved_warnings=warnings_list,
        errors=errors_list,
        automatic_corrections=corrections_list,
    )
