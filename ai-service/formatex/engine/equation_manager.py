"""IEEE Mathematical Equation Manager (single-column overflow protection & AMS formatting)."""

from __future__ import annotations

import re
from .schema import EquationAsset


def _clean_equation_inner(raw_math: str) -> tuple[str, bool, bool]:
    """
    Clean raw math body from Markdown/KaTeX entities, removing bogus \\resizebox or explicit \\tag.
    Returns (cleaned_latex, was_explicitly_multiline, looks_wide).
    """
    s = raw_math.strip()
    s = re.sub(r"</?(?:p|div|span|br)\b[^>]*>", " ", s, flags=re.I)
    s = s.replace("&amp;", "&").replace("&lt;", "<").replace("&gt;", ">")
    s = s.replace("\t", " ")
    # Strip forced \tag{N} because IEEE equation environment numbers automatically sequentially
    s = re.sub(r"\\tag\{[^}]*\}", "", s).strip()
    # Unwrap accidental $$ inside equation
    s = s.strip("$").strip()
    # Replace unicode math symbols safely
    for uni, tex in [
        ("×", r"\times "),
        ("≤", r"\le "),
        ("≥", r"\ge "),
        ("≠", r"\neq "),
        ("≈", r"\approx "),
        ("∈", r"\in "),
        ("∑", r"\sum "),
        ("∏", r"\prod "),
        ("∞", r"\infty "),
        ("→", r"\to "),
        ("←", r"\leftarrow "),
        ("δ", r"\delta "),
        ("ϵ", r"\epsilon "),
        ("ε", r"\epsilon "),
        ("α", r"\alpha "),
        ("β", r"\beta "),
        ("γ", r"\gamma "),
        ("λ", r"\lambda "),
        ("θ", r"\theta "),
        ("σ", r"\sigma "),
        ("μ", r"\mu "),
        ("∇", r"\nabla "),
        ("∂", r"\partial "),
    ]:
        s = s.replace(uni, tex)

    is_multiline = bool(
        r"\\" in s
        or r"\begin{aligned}" in s
        or r"\begin{align" in s
        or r"\begin{cases}" in s
        or r"\begin{split}" in s
        or r"\begin{multline" in s
    )

    # Heuristic width outside commands/braces to prevent single-column (3.5in) Overfull \hbox
    visible_len = len(re.sub(r"\\[a-zA-Z]+|[{}^_\s]", "", s))
    looks_wide = visible_len > 44 or len(s) > 78
    return s, is_multiline, looks_wide


def build_equation_asset(raw_math: str, eq_index: int) -> EquationAsset:
    """Create normalized EquationAsset from raw $$...$$ or \\[...\\] expression."""
    cleaned, is_multiline, looks_wide = _clean_equation_inner(raw_math)
    return EquationAsset(
        eq_id=f"eq_{eq_index}",
        latex=cleaned,
        label=f"eq:eq_{eq_index}",
        numbered=True,
        multiline=is_multiline,
        is_wide=looks_wide,
    )


def _split_wide_equation(expr: str) -> str:
    """
    Safely wrap a wide equation into a left-aligned AMS `aligned` block inside `equation`
    splitting cleanly before `+`, `-`, `=` (at depth 0, or depth <= 1 with \\left/\\right normalized to \\bigl/\\bigr)
    so each line fits well inside a 3.5in IEEE column.
    """
    if any(env in expr for env in (r"\begin{aligned}", r"\begin{split}", r"\begin{cases}", r"\begin{multline")):
        return expr

    def _collect_segments(work_expr: str, max_bracket_depth: int) -> List[str]:
        segments: List[str] = []
        cur_buf: List[str] = []
        brace_depth = 0
        bracket_depth = 0
        vis_since_split = 0
        in_cmd = False
        i = 0
        while i < len(work_expr):
            ch = work_expr[i]
            if ch == "\\":
                # Escaped brace \{ or \} belongs to bracket depth, NOT TeX group braces
                nxt = work_expr[i + 1] if i + 1 < len(work_expr) else ""
                if nxt in "{}[]":
                    cur_buf.append(ch + nxt)
                    i += 2
                    vis_since_split += 1
                    continue
                in_cmd = True
                cur_buf.append(ch)
                i += 1
                continue
            if in_cmd and not ch.isalpha():
                in_cmd = False

            if ch == "{":
                brace_depth += 1
            elif ch == "}":
                brace_depth = max(0, brace_depth - 1)
            elif ch in "[(":
                bracket_depth += 1
            elif ch in "])":
                bracket_depth = max(0, bracket_depth - 1)
            elif not in_cmd and ch not in " ^_":
                vis_since_split += 1

            # NEVER split inside TeX `{...}` group braces (`brace_depth == 0` required); allow bracket_depth <= max_bracket_depth
            if brace_depth == 0 and bracket_depth <= max_bracket_depth and vis_since_split >= 14 and ch in ("+", "-"):
                seg_str = "".join(cur_buf).strip()
                if seg_str:
                    segments.append(seg_str)
                cur_buf = [ch]
                vis_since_split = 1
            else:
                cur_buf.append(ch)
                if brace_depth == 0 and bracket_depth <= max_bracket_depth and ch == "=" and vis_since_split >= 12:
                    segments.append("".join(cur_buf).strip())
                    cur_buf = []
                    vis_since_split = 0
            i += 1

        tail = "".join(cur_buf).strip()
        if tail:
            segments.append(tail)
        return segments

    segments = _collect_segments(expr, max_bracket_depth=0)
    if len(segments) <= 1:
        # Unbalanced \left / \right cannot span alignment lines; normalize to \big before splitting inside [...]
        norm_expr = re.sub(r"\\left\s*([\[(\{])", r"\\bigl\1", expr)
        norm_expr = re.sub(r"\\right\s*([\])\}])", r"\\bigr\1", norm_expr)
        norm_expr = norm_expr.replace(r"\left.", "").replace(r"\right.", "")
        segments = _collect_segments(norm_expr, max_bracket_depth=1)

    if len(segments) <= 1:
        return expr

    # Pack short adjacent pieces while respecting single-column ~32 visible char budget
    packed: List[str] = [segments[0]]
    for seg in segments[1:]:
        cand = f"{packed[-1]} {seg}"
        cand_vis = len(re.sub(r"\\[a-zA-Z]+|[{}^_\s]", "", cand))
        if cand_vis <= 32 and len(packed) >= 1 and packed[-1] != segments[0]:
            packed[-1] = cand
        else:
            packed.append(seg)

    if len(packed) <= 1:
        return expr

    aligned_lines = [f"& {packed[0]} \\\\"]
    for j, line_seg in enumerate(packed[1:]):
        sep = r" \\" if j < len(packed) - 2 else ""
        aligned_lines.append(f"& \\quad {line_seg}{sep}")
    return "\\begin{aligned}\n" + "\n".join(aligned_lines) + "\n\\end{aligned}"


def render_equation_latex(eq: EquationAsset) -> str:
    """Render IEEE-compliant numbered equation (single-column safe, AMS align/split aware)."""
    body = eq.latex.strip()
    if not body:
        return ""

    # Strip outer begin/end if double wrapped
    m_outer = re.match(r"^\\begin\{(equation\*?|align\*?)\}([\s\S]*)\\end\{\1\}$", body)
    if m_outer:
        body = m_outer.group(2).strip()

    if eq.is_wide and not eq.multiline:
        body = _split_wide_equation(body)

    label_cmd = f"\\label{{{eq.label}}}\n" if eq.label else ""
    if r"\begin{multline" in body:
        return f"{body}\n"

    env = "equation" if eq.numbered else "equation*"
    return f"\\begin{{{env}}}\n{label_cmd}{body}\n\\end{{{env}}}"
