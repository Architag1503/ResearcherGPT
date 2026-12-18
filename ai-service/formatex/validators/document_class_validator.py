"""Validator 1: IEEE Document Class & Class Options."""

from __future__ import annotations

import re
from typing import List
from ..engine.schema import CheckStatus, ValidationCheckItem
from ..engine.template_manager import IEEEProfile


def validate_document_class(latex: str, profile: IEEEProfile) -> List[ValidationCheckItem]:
    items: List[ValidationCheckItem] = []
    m = re.search(r"\\documentclass(?:\[([^\]]*)\])?\{([A-Za-z0-9_-]+)\}", latex)
    if not m:
        items.append(
            ValidationCheckItem(
                name="document_class_present",
                category="document_class",
                status=CheckStatus.FAIL,
                message="Missing \\documentclass declaration in LaTeX source.",
            )
        )
        return items

    opts = [o.strip() for o in (m.group(1) or "").split(",") if o.strip()]
    doc_cls = m.group(2).strip()
    expected_cls, expected_opts, used_fb = profile.active_class_and_options()

    if doc_cls != expected_cls:
        items.append(
            ValidationCheckItem(
                name="document_class_match",
                category="document_class",
                status=CheckStatus.FAIL,
                message=f"Expected \\documentclass '{expected_cls}' for {profile.display_name}, found '{doc_cls}'.",
                details={"expected": expected_cls, "actual": doc_cls},
            )
        )
    elif used_fb:
        items.append(
            ValidationCheckItem(
                name="document_class_match",
                category="document_class",
                status=CheckStatus.WARNING,
                message=f"Using fallback IEEEtran options {expected_opts} (proprietary '{profile.document_class}.cls' not installed).",
                details={"expected": profile.document_class, "actual": doc_cls, "options": opts},
            )
        )
    else:
        missing_opts = [o for o in expected_opts if o not in opts]
        if missing_opts:
            items.append(
                ValidationCheckItem(
                    name="document_class_options",
                    category="document_class",
                    status=CheckStatus.FAIL,
                    message=f"Missing required IEEE class options {missing_opts} for {profile.display_name}.",
                    details={"expected_options": expected_opts, "actual_options": opts},
                )
            )
        else:
            items.append(
                ValidationCheckItem(
                    name="document_class_match",
                    category="document_class",
                    status=CheckStatus.PASS,
                    message=f"Verified official document class '\\documentclass[{','.join(opts)}]{{{doc_cls}}}'.",
                    details={"document_class": doc_cls, "options": opts},
                )
            )

    return items
