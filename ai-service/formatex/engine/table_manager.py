"""IEEE Table Manager (booktabs + tabularx column wrapping, top captions, wide float promotion)."""

from __future__ import annotations

import re
from typing import List, Optional, Tuple
from .schema import TableAsset


def _clean_cell_text(raw: str) -> str:
    txt = re.sub(r"<[^>]+>", " ", str(raw or ""))
    txt = (
        txt.replace("&amp;", "&")
        .replace("&lt;", "<")
        .replace("&gt;", ">")
        .replace("&times;", "x")
        .replace("×", "x")
        .replace("±", "$\\pm$")
        .replace("≤", "$\\le$")
        .replace("≥", "$\\ge$")
        .replace("→", "$\\to$")
    )
    txt = txt.replace("\t", " ").replace("\r", " ").replace("\n", " ")
    return re.sub(r"\s+", " ", txt).strip()


def _strip_table_caption_prefix(raw: str) -> str:
    clean = re.sub(r"<[^>]+>", " ", str(raw or "")).replace("\t", " ")
    clean = re.sub(r"\s+", " ", clean).strip()
    clean = re.sub(r"^(?:TABLE|Table)\s*[IVXLCDM\d]*\s*[:.\-\u2014]*\s*", "", clean, flags=re.I).strip()
    return clean.rstrip(".") or "Comparative Experimental Evaluation"


def parse_html_table(html_fragment: str, table_id: str, fallback_caption: str = "") -> Optional[TableAsset]:
    """Parse an HTML `<div class='ieee-table-container'>` or `<table>` into a structured TableAsset."""
    cap_m = (
        re.search(r'<div[^>]*class=["\']ieee-table-title["\'][^>]*>([\s\S]*?)</div>', html_fragment, re.I)
        or re.search(r'<div[^>]*class=["\']table-caption["\'][^>]*>([\s\S]*?)</div>', html_fragment, re.I)
        or re.search(r'<caption[^>]*>([\s\S]*?)</caption>', html_fragment, re.I)
    )
    caption = _strip_table_caption_prefix(cap_m.group(1) if cap_m else fallback_caption)

    rows_raw = re.findall(r"<tr[^>]*>([\s\S]*?)</tr>", html_fragment, re.I)
    if not rows_raw:
        return None

    headers: List[str] = []
    body_rows: List[List[str]] = []
    for ri, r_html in enumerate(rows_raw):
        cells = re.findall(r"<(t[dh])[^>]*>([\s\S]*?)</t[dh]>", r_html, re.I)
        if not cells:
            continue
        cleaned = [_clean_cell_text(c[1]) for c in cells]
        if all(re.match(r"^:?-{2,}:?$", c) for c in cleaned if c):
            continue
        has_th = any(c[0].lower() == "th" for c in cells)
        if (ri == 0 or has_th) and not headers:
            headers = cleaned
        else:
            body_rows.append(cleaned)

    if not headers and body_rows:
        headers = body_rows.pop(0)
    if not headers:
        return None

    col_count = len(headers)
    norm_rows = [r[:col_count] + [""] * max(0, col_count - len(r)) for r in body_rows]

    # Decide single-column vs double-column based on column count & max row char budget
    max_row_chars = max([sum(len(c) for c in r) for r in ([headers] + norm_rows)], default=0)
    span_two = col_count >= 5 or max_row_chars > 90 or 'data-span-mode="wide"' in html_fragment

    return TableAsset(
        table_id=table_id,
        caption=caption,
        label=f"tab:{table_id}",
        headers=headers,
        rows=norm_rows,
        span_two_columns=span_two,
        use_tabularx=True,
        placement="!t",
        font_size="scriptsize" if col_count >= 6 else "footnotesize",
    )


def parse_markdown_table(md_text: str, table_id: str, caption_hint: str = "") -> Optional[TableAsset]:
    """Parse a Markdown pipe-table into a structured TableAsset."""
    lines = [ln.strip() for ln in md_text.strip().splitlines() if ln.strip()]
    if len(lines) < 2:
        return None

    def split_row(ln: str) -> List[str]:
        return [_clean_cell_text(c) for c in ln.strip("|").split("|")]

    headers = split_row(lines[0])
    if not headers:
        return None
    col_count = len(headers)

    rows: List[List[str]] = []
    for ln in lines[1:]:
        cells = split_row(ln)
        if all(re.match(r"^:?-{2,}:?$", c.replace(" ", "")) for c in cells if c):
            continue
        rows.append(cells[:col_count] + [""] * max(0, col_count - len(cells)))

    max_row_chars = max([sum(len(c) for c in r) for r in ([headers] + rows)], default=0)
    span_two = col_count >= 5 or max_row_chars > 90

    return TableAsset(
        table_id=table_id,
        caption=_strip_table_caption_prefix(caption_hint),
        label=f"tab:{table_id}",
        headers=headers,
        rows=rows,
        span_two_columns=span_two,
        use_tabularx=True,
        placement="!t",
        font_size="scriptsize" if col_count >= 6 else "footnotesize",
    )


def _infer_column_specs(headers: List[str], rows: List[List[str]]) -> str:
    """
    Choose smart `tabularx` column definitions:
    - Numeric/short columns use compact `l` / `c`
    - Descriptive text columns use wrapped `>{\\raggedright\\arraybackslash}X`
    Ensuring at least one `X` column exists so tabularx expands cleanly to columnwidth/textwidth.
    """
    col_count = len(headers)
    if col_count == 0:
        return "l"
    if col_count == 1:
        return r">{\raggedright\arraybackslash}X"

    max_lens: List[int] = []
    is_numeric_col: List[bool] = []
    for ci in range(col_count):
        vals = [headers[ci]] + [r[ci] for r in rows if ci < len(r)]
        max_l = max((len(v) for v in vals), default=0)
        max_lens.append(max_l)
        body_vals = [r[ci].strip() for r in rows if ci < len(r) and r[ci].strip()]
        num_like = bool(body_vals) and all(re.match(r"^[~<>+\-\d.,%()±x\s]+$", v) for v in body_vals) and max_l <= 14
        is_numeric_col.append(num_like)

    specs: List[str] = []
    x_assigned = 0
    for ci in range(col_count):
        if not is_numeric_col[ci] and (max_lens[ci] >= 12 or ci == 0):
            specs.append(r">{\raggedright\arraybackslash}X")
            x_assigned += 1
        elif is_numeric_col[ci]:
            specs.append("c")
        else:
            specs.append("l")

    if x_assigned == 0:
        # Promote longest column to raggedright X so tabularx width target works strictly
        widest = max(range(col_count), key=lambda idx: max_lens[idx])
        specs[widest] = r">{\raggedright\arraybackslash}X"

    return " ".join(specs)


def render_table_latex(tbl: TableAsset, escape_cell_fn) -> str:
    """
    Render an IEEE-compliant booktabs + tabularx table.
    - Caption appears ABOVE the tabular environment (official IEEE style).
    - No blind shrinking with \\resizebox; text wraps naturally via tabularx X columns.
    """
    env = "table*" if tbl.span_two_columns else "table"
    width_macro = r"\textwidth" if tbl.span_two_columns else r"\columnwidth"
    col_spec = _infer_column_specs(tbl.headers, tbl.rows)
    cap_clean = escape_cell_fn(tbl.caption)
    label = tbl.label or f"tab:{tbl.table_id}"
    font_cmd = f"\\{tbl.font_size}" if tbl.font_size else r"\footnotesize"

    lines = [
        f"\\begin{{{env}}}[{tbl.placement or '!t'}]",
        r"\centering",
        f"\\caption{{{cap_clean}}}",
        f"\\label{{{label}}}",
        font_cmd,
        r"\renewcommand{\arraystretch}{1.15}",
        r"\setlength{\tabcolsep}{4pt}",
        f"\\begin{{tabularx}}{{{width_macro}}}{{{col_spec}}}",
        r"\toprule",
    ]

    head_cells = [f"\\textbf{{{escape_cell_fn(h)}}}" for h in tbl.headers]
    lines.append(" & ".join(head_cells) + r" \\")
    lines.append(r"\midrule")

    for row in tbl.rows:
        padded = row[: len(tbl.headers)] + [""] * max(0, len(tbl.headers) - len(row))
        escaped = [escape_cell_fn(c) for c in padded]
        lines.append(" & ".join(escaped) + r" \\")

    lines.extend(
        [
            r"\bottomrule",
            r"\end{tabularx}",
            f"\\end{{{env}}}",
        ]
    )
    return "\n".join(lines)
