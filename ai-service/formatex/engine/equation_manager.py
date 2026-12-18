"""IEEE Mathematical Equation Manager (single-column overflow protection & AMS formatting)."""

from __future__ import annotations

import re
from typing import List, Optional, Tuple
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


def _visible_math_len(expr: str) -> int:
    # Count readable characters while preserving words inside \text{...}
    stripped = re.sub(r"\\text(?:bf|it|tt|rm)?\{([^}]*)\}", r"\1", expr)
    stripped = re.sub(r"\\(?:left|right|bigl|bigr|quad|qquad|sum|prod|frac|sqrt|mathcal|mathbb)\b", "X", stripped)
    stripped = re.sub(r"\\[a-zA-Z]+|[{}^_\s]", "", stripped)
    return len(stripped)


def _wrap_single_math_line(expr: str, indent_prefix: str = "") -> List[str]:
    """
    Break one oversized mathematical expression across binary/multiplicative operators
    (`=`, `+`, `-`, `\\times`, `\\cdot`, `\\otimes`, `\\oplus`) so each line fits a 3.5in IEEE column.
    """
    # Normalize alignment ampersands and unbalanced \left / \right before multi-line break candidates
    work = re.sub(r"(?<!\\)&", " ", expr.strip())
    work = re.sub(r"\s+", " ", work).strip()
    work = re.sub(r"\\left\s*([\[(\{])", r"\\bigl\1", work)
    work = re.sub(r"\\right\s*([\])\}])", r"\\bigr\1", work)
    work = work.replace(r"\left.", "").replace(r"\right.", "")

    def collect(src: str, max_bracket_depth: int) -> List[str]:
        segments: List[str] = []
        buf: List[str] = []
        brace_depth = 0
        bracket_depth = 0
        vis_since_split = 0
        in_cmd = False
        i = 0
        while i < len(src):
            ch = src[i]
            if ch == "\\":
                nxt = src[i + 1] if i + 1 < len(src) else ""
                if nxt in "{}[]":
                    buf.append(ch + nxt)
                    i += 2
                    vis_since_split += 1
                    continue
                # Check multi-char operator macro like \times, \cdot, \otimes, \oplus
                m_op = re.match(r"\\(?:times|cdot|otimes|oplus|cup|cap)\b", src[i:])
                if m_op and brace_depth == 0 and bracket_depth <= max_bracket_depth and vis_since_split >= 12:
                    op = m_op.group(0)
                    seg = "".join(buf).strip()
                    if seg:
                        segments.append(seg)
                    buf = [op]
                    i += len(op)
                    vis_since_split = len(op)
                    in_cmd = False
                    continue
                in_cmd = True
                buf.append(ch)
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

            if brace_depth == 0 and bracket_depth <= max_bracket_depth and vis_since_split >= 12 and ch in ("+", "-"):
                seg = "".join(buf).strip()
                if seg:
                    segments.append(seg)
                buf = [ch]
                vis_since_split = 1
            else:
                buf.append(ch)
            i += 1

        tail = "".join(buf).strip()
        if tail:
            segments.append(tail)
        return segments

    def split_top_level_eq(src: str) -> Optional[Tuple[str, str]]:
        bd = 0
        pd = 0
        in_c = False
        for i, ch in enumerate(src):
            if ch == "\\":
                in_c = True
                continue
            if in_c and not ch.isalpha():
                in_c = False
            if ch == "{":
                bd += 1
            elif ch == "}":
                bd = max(0, bd - 1)
            elif ch in "[(":
                pd += 1
            elif ch in "])":
                pd = max(0, pd - 1)
            elif ch == "=" and bd == 0 and pd == 0 and not indent_prefix.startswith("&="):
                lhs = src[:i].strip()
                rhs = src[i + 1 :].strip()
                if lhs and rhs:
                    return lhs, rhs
        return None

    eq_split = split_top_level_eq(work)
    lhs_part = ""
    rhs_work = work
    if eq_split:
        lhs_part, rhs_work = eq_split

    segs = collect(rhs_work, max_bracket_depth=0)
    if len(segs) <= 1:
        segs = collect(rhs_work, max_bracket_depth=1)
    if not lhs_part and len(segs) <= 1:
        return [expr.strip()]

    packed: List[str] = [segs[0]]
    for seg in segs[1:]:
        cand = f"{packed[-1]} {seg}"
        if _visible_math_len(cand) <= 34 and packed[-1] != segs[0]:
            packed[-1] = cand
        else:
            packed.append(seg)

    out_lines: List[str] = []
    if lhs_part:
        combined_first = f"{lhs_part} &= {packed[0]}"
        if _visible_math_len(combined_first) <= 40:
            out_lines.append(combined_first)
        else:
            out_lines.append(f"& {lhs_part}")
            out_lines.append(f"&= {packed[0]}")
        for rem in packed[1:]:
            out_lines.append(f"& \\quad {rem}")
        return out_lines

    for idx, line_seg in enumerate(packed):
        clean_seg = line_seg.strip()
        if idx == 0:
            out_lines.append(f"{indent_prefix}{clean_seg}" if indent_prefix else f"& {clean_seg}")
        else:
            out_lines.append(f"& \\quad {clean_seg}")
    return out_lines


def _split_wide_equation(expr: str) -> str:
    """
    Safely wrap single-line or pre-wrapped `aligned` / `split` wide equations so every line
    fits cleanly inside a 3.5in IEEE column without \\hbox overflow.
    """
    if any(env in expr for env in (r"\begin{cases}", r"\begin{multline")):
        return expr

    m_align = re.match(r"^\\begin\{(aligned|split)\}([\s\S]*)\\end\{\1\}$", expr.strip())
    if m_align:
        env_name = m_align.group(1)
        inner_lines = [ln.strip() for ln in m_align.group(2).split(r"\\") if ln.strip()]
        rewrapped: List[str] = []
        changed = False
        for ln in inner_lines:
            if _visible_math_len(ln) > 36:
                prefix = "&= " if ln.startswith("&=") else ("& " if ln.startswith("&") else "")
                ln_body = re.sub(r"^&=?\s*", "", ln)
                split_parts = _wrap_single_math_line(ln_body, indent_prefix=prefix)
                if len(split_parts) > 1:
                    changed = True
                    if prefix == "&= ":
                        split_parts[0] = "&= " + re.sub(r"^&\s*=?\s*", "", split_parts[0])
                    rewrapped.extend(split_parts)
                    continue
            rewrapped.append(ln if ln.startswith("&") else f"& {ln}")
        if not changed:
            return expr
        return (
            f"\\begin{{{env_name}}}\n"
            + " \\\\\n".join(rewrapped)
            + f"\n\\end{{{env_name}}}"
        )

    lines_out = _wrap_single_math_line(expr)
    if len(lines_out) <= 1:
        return expr
    return "\\begin{aligned}\n" + " \\\\\n".join(lines_out) + "\n\\end{aligned}"


def render_equation_latex(eq: EquationAsset) -> str:
    """Render IEEE-compliant numbered equation (single-column safe, AMS align/split aware)."""
    body = eq.latex.strip()
    if not body:
        return ""

    # Strip outer begin/end if double wrapped
    m_outer = re.match(r"^\\begin\{(equation\*?|align\*?)\}([\s\S]*)\\end\{\1\}$", body)
    if m_outer:
        body = m_outer.group(2).strip()

    if eq.is_wide or any(_visible_math_len(ln) > 36 for ln in body.split(r"\\")):
        body = _split_wide_equation(body)

    label_cmd = f"\\label{{{eq.label}}}\n" if eq.label else ""
    if r"\begin{multline" in body:
        return f"{body}\n"

    env = "equation" if eq.numbered else "equation*"
    return f"\\begin{{{env}}}\n{label_cmd}{body}\n\\end{{{env}}}"
