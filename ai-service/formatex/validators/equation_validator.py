"""Validator 9: IEEE Equation Envs, Balance & Display Math Compliance."""

from __future__ import annotations

import re
from typing import List
from ..engine.schema import CheckStatus, ValidationCheckItem


def validate_equations(latex: str) -> List[ValidationCheckItem]:
    # Check inside \begin{document}...\end{document} for unconverted $$...$$
    doc_m = re.search(r"\\begin\{document\}([\s\S]*)\\end\{document\}", latex)
    body = doc_m.group(1) if doc_m else latex

    raw_dollars = re.findall(r"\$\$[\s\S]*?\$\$", body)
    eq_envs = re.findall(r"\\begin\{(equation\*?|align\*?|multline\*?|IEEEeqnarray\*?)\}([\s\S]*?)\\end\{\1\}", body)

    if not eq_envs and not raw_dollars:
        return [
            ValidationCheckItem(
                name="equation_compliance",
                category="equations",
                status=CheckStatus.NOT_APPLICABLE,
                message="No display equation environments present in manuscript.",
            )
        ]

    issues: List[str] = []
    if raw_dollars:
        issues.append(f"Found {len(raw_dollars)} raw $$...$$ TeX delimiters instead of LaTeX equation/align environments")

    for i, (env, inner) in enumerate(eq_envs, 1):
        if inner.count("{") != inner.count("}"):
            issues.append(f"Equation {i} ({env}) has unbalanced curly braces")
        if r"\resizebox" in inner:
            issues.append(f"Equation {i} uses \\resizebox shrinkage hack instead of split/multline")

    if issues:
        return [
            ValidationCheckItem(
                name="equation_compliance",
                category="equations",
                status=CheckStatus.FAIL,
                message="; ".join(issues[:5]),
                details={"issues": issues},
            )
        ]

    return [
        ValidationCheckItem(
            name="equation_compliance",
            category="equations",
            status=CheckStatus.PASS,
            message=f"All {len(eq_envs)} display equations use valid numbered AMS/IEEE math environments.",
        )
    ]
