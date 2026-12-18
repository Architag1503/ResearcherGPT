"""Document Normalizer: converts heterogeneous manuscripts (JSON, Markdown, HTML) into typed PaperContent IR."""

from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Tuple
from .bibliography_manager import deduplicate_references, rewrite_numeric_citations_to_bibtex
from .equation_manager import build_equation_asset
from .figure_manager import ascii_diagram_to_tikz, mermaid_to_tikz
from .schema import (
    AuthorInfo,
    ContentBlock,
    FigureAsset,
    PaperContent,
    PaperMetadata,
    SectionNode,
    TableAsset,
)
from .table_manager import parse_html_table, parse_markdown_table


_FORBIDDEN_LAYOUT_PATTERNS = [
    (r"\\usepackage\s*(?:\[[^\]]*\])?\s*\{geometry\}", "Removed unauthorized geometry package import"),
    (r"\\geometry\s*\{[^}]*\}", "Removed unauthorized \\geometry{...} override"),
    (
        r"\\setlength\s*\{\s*\\(?:textwidth|textheight|oddsidemargin|evensidemargin|topmargin|columnsep|hoffset|voffset)[^}]*\}\s*\{[^}]*\}",
        "Removed unauthorized page dimension \\setlength override",
    ),
    (
        r"\\(?:topmargin|oddsidemargin|evensidemargin|textwidth|textheight|hoffset|voffset)\s*=\s*[^\n]+",
        "Removed unauthorized page dimension assignment",
    ),
    (r"\\fontsize\s*\{[^}]*\}\s*\{[^}]*\}(?:\s*\\selectfont)?", "Removed unauthorized \\fontsize override"),
    (r"\\vspace\*?\s*\{\s*-[0-9.]+\s*(?:pt|mm|cm|in|em|ex)\s*\}", "Removed excessive negative vertical spacing"),
    (r"\\hspace\*?\s*\{\s*-[0-9.]+\s*(?:pt|mm|cm|in|em|ex)\s*\}", "Removed negative horizontal spacing"),
    (r"\\write18\s*\{[^}]*\}", "Removed unsafe \\write18 command"),
    (r"\\(?:input|include)\s*\{[^}]*\}", "Removed arbitrary \\input/\\include directive from prose"),
]


def _clean_whitespace(s: str) -> str:
    s = str(s or "").replace("\r\n", "\n").replace("\r", "\n").replace("\t", " ")
    return re.sub(r"[ \t]+", " ", s).strip()


def _clean_heading_label(raw_title: str) -> Tuple[str, int]:
    """Strip markdown hashes, duplicate Roman/Arabic prefixes, and trailing punctuation."""
    s = re.sub(r"<[^>]+>", " ", str(raw_title or "")).replace("\t", " ").strip()
    s = re.sub(r"^#+\s*", "", s).strip()
    # Repeated prefixes like "III. III. Methodology" or "1. 1. Intro"
    s = re.sub(r"^([IVXLCDM]+)\.?\s+\1(?:\.|\s+|$)\s*", r"\1. ", s, flags=re.I)
    s = re.sub(r"^(\d+)\.?\s+\1(?:\.|\s+|$)\s*", r"\1. ", s)

    # Strip single leading "1.", "1.2", "A.", "I.", "IV." etc.
    level = 1
    m_sub2 = re.match(r"^\d+\.\d+\.\d+[.)]?\s+(.+)$", s)
    m_sub1 = re.match(r"^(?:[A-Z]|\d+\.\d+)[.)]\s+(.+)$", s)
    m_top = re.match(r"^(?:[IVXLCDM]+|\d+)[.)]\s+(.+)$", s, flags=re.I)
    if m_sub2:
        s = m_sub2.group(1).strip()
        level = 3
    elif m_sub1:
        s = m_sub1.group(1).strip()
        level = 2
    elif m_top:
        s = m_top.group(1).strip()
        level = 1

    # Restore title casing if all caps (unless acronym-heavy short phrase)
    if s.isupper() and len(s) > 4:
        s = s.title()
        # Preserve well-known acronyms
        for acr in (
            "AI", "RAG", "GraphRAG", "GraphFusion-RAG", "TG-RAG", "LLM", "LLMs",
            "NLP", "API", "IEEE", "GPU", "CPU", "BM25", "HNSW", "RRF", "KG",
            "QA", "BFS", "PRD", "SAS", "MRR", "EM", "F1", "GSS"
        ):
            s = re.sub(rf"\b{re.escape(acr)}\b", acr, s, flags=re.I)
    return s, level


def _strip_forbidden_overrides(raw_text: str) -> Tuple[str, List[str]]:
    cleaned = raw_text
    notes: List[str] = []
    for pat, msg in _FORBIDDEN_LAYOUT_PATTERNS:
        if re.search(pat, cleaned, flags=re.I):
            cleaned = re.sub(pat, "", cleaned, flags=re.I)
            notes.append(msg)
    return cleaned, notes


def _convert_html_inline_formatting(text: str) -> str:
    """Convert basic safe HTML/KaTeX tags to neutral Markdown/text markers before block extraction."""
    s = text
    # Strip already-rendered KaTeX span bloat, keeping annotation LaTeX if present
    s = re.sub(
        r'<span[^>]*class=["\']katex-display["\'][^>]*>[\s\S]*?<annotation[^>]*encoding=["\']application/x-tex["\'][^>]*>([\s\S]*?)</annotation>[\s\S]*?</span>\s*</span>',
        lambda m: f"\n$$\n{m.group(1).strip()}\n$$\n",
        s,
        flags=re.I,
    )
    s = re.sub(
        r'<span[^>]*class=["\']katex["\'][^>]*>[\s\S]*?<annotation[^>]*encoding=["\']application/x-tex["\'][^>]*>([\s\S]*?)</annotation>[\s\S]*?</span>\s*</span>',
        lambda m: f"${m.group(1).strip()}$",
        s,
        flags=re.I,
    )
    s = re.sub(r"<br\s*/?>", "\n", s, flags=re.I)
    s = re.sub(r"<(?:strong|b)>([\s\S]*?)</(?:strong|b)>", r"**\1**", s, flags=re.I)
    s = re.sub(r"<(?:em|i)>([\s\S]*?)</(?:em|i)>", r"*\1*", s, flags=re.I)
    s = re.sub(r"<code>([\s\S]*?)</code>", r"`\1`", s, flags=re.I)
    s = re.sub(r"</p>\s*", "\n\n", s, flags=re.I)
    s = re.sub(r"<p[^>]*>\s*", "", s, flags=re.I)
    s = re.sub(r"<li[^>]*>\s*", "\n- ", s, flags=re.I)
    s = re.sub(r"</li>", "", s, flags=re.I)
    s = re.sub(r"</?(?:ul|ol|div|span|section|article|main|aside|nav)[^>]*>", "", s, flags=re.I)
    return s


def _extract_blocks_from_raw(
    raw_content: str,
    *,
    section_title: str,
    fig_counter: List[int],
    table_counter: List[int],
    eq_counter: List[int],
    seen_para_hashes: set,
    stripped_notes: List[str],
) -> List[ContentBlock]:
    """Parse section body into ordered ContentBlock tokens cleanly."""
    if not raw_content or not raw_content.strip():
        return []

    text, override_msgs = _strip_forbidden_overrides(raw_content.replace("\t", " "))
    stripped_notes.extend(override_msgs)

    # Hold structural elements via placeholders so inline HTML stripping doesn't mangle tables/figures/math
    placeholders: Dict[str, ContentBlock] = {}

    def put_placeholder(prefix: str, blk: ContentBlock) -> str:
        key = f"\n\n@@BLOCK_{prefix}_{len(placeholders)}@@\n\n"
        placeholders[key.strip()] = blk
        return key

    # 1. HTML tables wrapped in .ieee-table-container or bare <table>
    def repl_html_tbl(m: re.Match) -> str:
        html_blk = m.group(0)
        tid = f"tbl_{table_counter[0]}"
        asset = parse_html_table(html_blk, tid, fallback_caption=f"{section_title} Evaluation Summary")
        if not asset:
            return ""
        table_counter[0] += 1
        return put_placeholder("TBL", ContentBlock(block_type="table", table=asset))

    text = re.sub(
        r'<div[^>]*class=["\'][^"\']*ieee-table-container[^"\']*["\'][^>]*>[\s\S]*?</table>\s*</div>',
        repl_html_tbl,
        text,
        flags=re.I,
    )
    text = re.sub(
        r'(?:<div[^>]*class=["\']table-caption["\'][^>]*>[\s\S]*?</div>\s*)?<table[^>]*>[\s\S]*?</table>',
        repl_html_tbl,
        text,
        flags=re.I,
    )

    # 2. Markdown pipe-tables (optional preceding Table caption line)
    def repl_md_tbl(m: re.Match) -> str:
        cap_hint = (m.group(1) or "").strip()
        tbl_md = m.group(2)
        tid = f"tbl_{table_counter[0]}"
        asset = parse_markdown_table(tbl_md, tid, caption_hint=cap_hint or f"{section_title} Quantitative Comparison")
        if not asset:
            return m.group(0)
        table_counter[0] += 1
        return put_placeholder("TBL", ContentBlock(block_type="table", table=asset))

    text = re.sub(
        r"(?:^(?:\*{0,2}Table\s+[IVXLCDM\d]*\s*[:.\-\u2014]?\s*([^\n]+?)\*{0,2})\n+)?(\|.+\|\n\|[-|: ]+\|\n(?:\|.+\|\n?)+)",
        repl_md_tbl,
        text,
        flags=re.I | re.M,
    )

    # 3. HTML <figure> or .diagram-container or <img>
    def repl_fig(m: re.Match) -> str:
        frag = m.group(0)
        img_m = re.search(r'<img[^>]+src=["\']([^"\']+)["\']', frag, re.I)
        alt_m = re.search(r'<img[^>]+alt=["\']([^"\']+)["\']', frag, re.I)
        cap_m = re.search(r'<figcaption[^>]*>([\s\S]*?)</figcaption>', frag, re.I)
        raw_cap = cap_m.group(1) if cap_m else (alt_m.group(1) if alt_m else "System Architecture Diagram")
        clean_cap = re.sub(r"<[^>]+>", " ", raw_cap)
        clean_cap = re.sub(r"\s+", " ", clean_cap).strip()
        # Strip leading Fig. N. / Figure N: prefix repeatedly after trimming leading spaces
        for _ in range(3):
            stripped_cap = re.sub(r"^(?:Fig\.?|Figure)\s*(?:\d+|[IVXLCDM]+)?\s*[:.\-\u2014]?\s*", "", clean_cap, flags=re.I).strip()
            if stripped_cap == clean_cap:
                break
            clean_cap = stripped_cap
        clean_cap = clean_cap or "System Architecture Diagram"

        # Check if HTML figure embeds mermaid or ASCII architecture source rather than raster path
        mmd_m = re.search(r'<code[^>]*class=["\'][^"\']*mermaid[^"\']*["\'][^>]*>([\s\S]*?)</code>', frag, re.I)
        pre_m = re.search(r'<pre[^>]*>([\s\S]*?)</pre>', frag, re.I)
        fid = f"fig_{fig_counter[0]}"
        fig_counter[0] += 1
        if mmd_m:
            tikz_code, span_two = mermaid_to_tikz(mmd_m.group(1))
            if tikz_code:
                return put_placeholder(
                    "FIG",
                    ContentBlock(
                        block_type="figure",
                        figure=FigureAsset(
                            fig_id=fid,
                            caption=clean_cap,
                            label=f"fig:{fid}",
                            kind="mermaid",
                            tikz_code=tikz_code,
                            raw_source=mmd_m.group(1),
                            span_two_columns=span_two,
                        ),
                    ),
                )
        if pre_m and not img_m:
            import html as html_lib
            import textwrap
            raw_pre = html_lib.unescape(re.sub(r"<[^>]+>", "", pre_m.group(1))).strip("\r\n")
            pre_src = textwrap.dedent(raw_pre)
            tikz_code = None
            span_two = False
            kind = "ascii"
            if any(c in pre_src for c in ("┌", "─", "┐", "│", "└", "┘", "├", "┤", "┬", "┴", "┼")):
                tikz_code, span_two = ascii_diagram_to_tikz(pre_src)
            elif re.match(r"^(?:graph|flowchart|sequenceDiagram)\b", pre_src, re.I):
                tikz_code, span_two = mermaid_to_tikz(pre_src)
                kind = "mermaid"
            if tikz_code:
                return put_placeholder(
                    "FIG",
                    ContentBlock(
                        block_type="figure",
                        figure=FigureAsset(
                            fig_id=fid,
                            caption=clean_cap,
                            label=f"fig:{fid}",
                            kind=kind,
                            tikz_code=tikz_code,
                            raw_source=pre_src,
                            span_two_columns=span_two,
                        ),
                    ),
                )
        if not img_m:
            return ""
        return put_placeholder(
            "FIG",
            ContentBlock(
                block_type="figure",
                figure=FigureAsset(
                    fig_id=fid,
                    caption=clean_cap,
                    label=f"fig:{fid}",
                    kind="image",
                    source_path=img_m.group(1).strip(),
                ),
            ),
        )

    text = re.sub(r"<figure[^>]*>[\s\S]*?</figure>", repl_fig, text, flags=re.I)
    text = re.sub(r'<div[^>]*class=["\']diagram-container[^"\']*["\'][^>]*>[\s\S]*?</div>', repl_fig, text, flags=re.I)
    text = re.sub(r"<img[^>]+>", repl_fig, text, flags=re.I)

    # 4. Fenced ```mermaid or ```algorithm blocks
    def repl_mermaid_fence(m: re.Match) -> str:
        code = m.group(1).strip()
        tikz_code, span_two = mermaid_to_tikz(code)
        if not tikz_code:
            return ""
        fid = f"fig_{fig_counter[0]}"
        fig_counter[0] += 1
        return put_placeholder(
            "FIG",
            ContentBlock(
                block_type="figure",
                figure=FigureAsset(
                    fig_id=fid,
                    caption="Proposed System Architecture and Execution Workflow",
                    label=f"fig:{fid}",
                    kind="mermaid",
                    tikz_code=tikz_code,
                    raw_source=code,
                    span_two_columns=span_two,
                ),
            ),
        )

    text = re.sub(r"```mermaid\s*\n([\s\S]*?)\n```", repl_mermaid_fence, text, flags=re.I)

    def repl_alg_fence(m: re.Match) -> str:
        code = m.group(1).strip()
        lines = code.splitlines()
        title = "Proposed Iterative Procedure"
        if lines and re.match(r"^(?:Algorithm|Alg\.?)\s*\d*[:.\s-]+", lines[0], re.I):
            title = re.sub(r"^(?:Algorithm|Alg\.?)\s*\d*[:.\s-]+", "", lines[0], flags=re.I).strip() or title
            lines = lines[1:]
        return put_placeholder(
            "ALG",
            ContentBlock(
                block_type="algorithm",
                algorithm_title=title,
                algorithm_body="\n".join(lines).strip(),
            ),
        )

    text = re.sub(r"```algorithm\s*\n([\s\S]*?)\n```", repl_alg_fence, text, flags=re.I)

    # 5. Bare Unicode ASCII box diagrams (e.g. `┌──────┐`) anywhere in prose lines
    raw_lines = text.split("\n")
    rebuilt_lines: List[str] = []
    ascii_buf: List[str] = []
    box_chars = ("┌", "─", "┐", "│", "└", "┘", "├", "┤", "┬", "┴", "┼")

    def flush_ascii_buf():
        nonlocal ascii_buf
        if len(ascii_buf) >= 3:
            diagram_src = "\n".join(ascii_buf)
            tikz_code, span_two = ascii_diagram_to_tikz(diagram_src)
            if tikz_code:
                fid = f"fig_{fig_counter[0]}"
                fig_counter[0] += 1
                cap = "Conceptual System Workflow Diagram"
                # Use immediately preceding label line if it ended with ':'
                if rebuilt_lines and rebuilt_lines[-1].strip().endswith(":") and len(rebuilt_lines[-1].strip()) < 70:
                    cap = rebuilt_lines.pop().strip().rstrip(":")
                ph = put_placeholder(
                    "FIG",
                    ContentBlock(
                        block_type="figure",
                        figure=FigureAsset(
                            fig_id=fid,
                            caption=cap,
                            label=f"fig:{fid}",
                            kind="ascii",
                            tikz_code=tikz_code,
                            raw_source=diagram_src,
                            span_two_columns=span_two,
                        ),
                    ),
                )
                rebuilt_lines.append(ph.strip())
                ascii_buf = []
                return
        rebuilt_lines.extend(ascii_buf)
        ascii_buf = []

    for ln in raw_lines:
        if any(c in ln for c in box_chars):
            ascii_buf.append(ln)
        else:
            if ascii_buf:
                flush_ascii_buf()
            rebuilt_lines.append(ln)
    if ascii_buf:
        flush_ascii_buf()
    text = "\n".join(rebuilt_lines)

    # 6. Display equations $$...$$ or \[...\] or \begin{equation}
    def repl_eq(m: re.Match) -> str:
        inner = m.group(1).strip()
        if not inner:
            return ""
        asset = build_equation_asset(inner, eq_counter[0])
        eq_counter[0] += 1
        return put_placeholder("EQ", ContentBlock(block_type="equation", equation=asset))

    text = re.sub(r"\$\$([\s\S]*?)\$\$", repl_eq, text)
    text = re.sub(r"\\\[([\s\S]*?)\\\]", repl_eq, text)
    text = re.sub(r"\\begin\{equation\*?\}([\s\S]*?)\\end\{equation\*?\}", repl_eq, text)

    # 7. Strip residual safe HTML wrappers & split into paragraphs / list blocks
    text = _convert_html_inline_formatting(text)

    blocks: List[ContentBlock] = []
    chunks = [c.strip() for c in re.split(r"\n\s*\n", text) if c.strip()]
    for chunk in chunks:
        if chunk in placeholders:
            blocks.append(placeholders[chunk])
            continue

        # Check if chunk contains inline placeholder alongside prose
        if "@@BLOCK_" in chunk:
            parts = re.split(r"(@@BLOCK_[A-Z]+_\d+@@)", chunk)
            for p in parts:
                p = p.strip()
                if not p:
                    continue
                if p in placeholders:
                    blocks.append(placeholders[p])
                else:
                    _append_text_or_list_block(p, blocks, seen_para_hashes)
            continue

        _append_text_or_list_block(chunk, blocks, seen_para_hashes)

    return blocks


def _sanitize_academic_prose(text: str) -> str:
    """Clean inline `[1] Author Name (YYYY)` APA clutter and spacing quote glitches."""
    s = re.sub(r"'\s+([^'\n]{3,180}?)'", r"'\1'", text)
    s = re.sub(r'"\s+([^"\n]{3,180}?)"', r'"\1"', s)
    # Convert `[1] Jiale Han (2021)` -> `Jiale Han [1]` (IEEE prose style)
    s = re.sub(
        r"\[(\d+)\]\s+([A-Z][A-Za-z.\-']+(?:\s+[A-Z][A-Za-z.\-']+){0,4})\s*\(\d{4}\)",
        r"\2 [\1]",
        s,
    )
    return re.sub(r"[ \t]{2,}", " ", s).strip()


def _append_text_or_list_block(chunk: str, blocks: List[ContentBlock], seen_hashes: set) -> None:
    lines = [ln.strip() for ln in chunk.splitlines() if ln.strip()]
    if not lines:
        return
    # Strip known legacy boilerplate duplicate sentence
    clean_flat = _sanitize_academic_prose(re.sub(r"\s+", " ", " ".join(lines)).strip())
    lower_flat = clean_flat.lower()
    if "mathematical modeling of the" in lower_flat and (
        "converts state-transition" in lower_flat or "state-transition weights conform" in lower_flat
    ):
        return

    # Check bulleted/numbered list (>= 2 list items)
    bullet_lines = [ln for ln in lines if re.match(r"^(?:[-*•]|\d+[.)])\s+.+", ln)]
    if len(bullet_lines) >= 2 and len(bullet_lines) >= len(lines) - 1:
        is_ordered = any(re.match(r"^\d+[.)]\s+", ln) for ln in bullet_lines)
        # Keep any non-list lead-in line as paragraph before list
        lead = [ln for ln in lines if ln not in bullet_lines]
        if lead:
            lead_txt = " ".join(lead)
            blocks.append(ContentBlock(block_type="paragraph", text=lead_txt))
        items = [re.sub(r"^(?:[-*•]|\d+[.)])\s+", "", ln).strip() for ln in bullet_lines]
        blocks.append(ContentBlock(block_type="list", items=items, ordered_list=is_ordered))
        return

    fp = re.sub(r"[^a-z0-9]", "", lower_flat)[:120]
    if len(fp) > 35 and fp in seen_hashes:
        return
    if len(fp) > 35:
        seen_hashes.add(fp)

    blocks.append(ContentBlock(block_type="paragraph", text=clean_flat))


def _parse_authors(raw_authors: Any) -> Tuple[List[AuthorInfo], bool]:
    if isinstance(raw_authors, list) and raw_authors:
        parsed: List[AuthorInfo] = []
        for a in raw_authors:
            if isinstance(a, dict):
                name = _clean_whitespace(a.get("name", ""))
                if not name:
                    continue
                parsed.append(
                    AuthorInfo(
                        name=name,
                        affiliation=_clean_whitespace(a.get("affiliation", "")),
                        department=_clean_whitespace(a.get("department", "")),
                        city_country=_clean_whitespace(a.get("city_country", a.get("location", ""))),
                        email=_clean_whitespace(a.get("email", "")),
                        orcid=_clean_whitespace(a.get("orcid", "")),
                        membership=_clean_whitespace(a.get("membership", "")),
                        is_corresponding=bool(a.get("is_corresponding", False)),
                    )
                )
            elif isinstance(a, str) and a.strip():
                parsed.append(AuthorInfo(name=_clean_whitespace(a)))
        if parsed:
            return parsed, True

    return [
        AuthorInfo(
            name="ResearcherGPT Manuscript Author",
            department="Department of Computer Science and Engineering",
            affiliation="ResearcherGPT Academic Workspace",
            email="author@institution.edu",
        )
    ], False


def _split_markdown_subsections(content: str, base_title: str) -> List[Tuple[int, str, str]]:
    """
    Split a section body containing markdown `### A. Title` or `<h4>...</h4>` subheadings
    into ordered (level, sub_title, sub_body) segments. First segment holds lead-in body at level 0.
    """
    # Convert <h3> / <h4> into ### / #### markers cleanly
    s = re.sub(r"<h3[^>]*>([\s\S]*?)</h3>", lambda m: f"\n### {m.group(1).strip()}\n", content, flags=re.I)
    s = re.sub(r"<h4[^>]*>([\s\S]*?)</h4>", lambda m: f"\n#### {m.group(1).strip()}\n", s, flags=re.I)

    matches = list(re.finditer(r"(?m)^(#{3,4})\s+(.+)$", s))
    if not matches:
        return [(1, base_title, s)]

    segments: List[Tuple[int, str, str]] = []
    lead = s[: matches[0].start()].strip()
    segments.append((1, base_title, lead))
    for i, m in enumerate(matches):
        lvl = 2 if len(m.group(1)) == 3 else 3
        sub_t, _ = _clean_heading_label(m.group(2))
        end_pos = matches[i + 1].start() if i + 1 < len(matches) else len(s)
        sub_body = s[m.end() : end_pos].strip()
        segments.append((lvl, sub_t, sub_body))
    return segments


def normalize_to_paper_content(
    manuscript: Any,
    publication_profile: str = "ieee_conference",
) -> PaperContent:
    """
    Convert raw DB paper dict, HTML string, or JSON manuscript into validated PaperContent IR.
    Does not leave raw HTML/control tabs/duplicated headings or broken citation numbering behind.
    """
    norm_warnings: List[str] = []
    stripped_notes: List[str] = []

    if isinstance(manuscript, PaperContent):
        return manuscript

    raw_title = "Untitled Research Manuscript"
    raw_abstract = ""
    raw_keywords: List[str] = []
    raw_ack = ""
    raw_sections: List[Dict[str, Any]] = []
    raw_refs: List[Any] = []
    raw_authors: Any = None
    running_left = ""
    running_right = ""

    if isinstance(manuscript, dict):
        if "metadata" in manuscript and isinstance(manuscript["metadata"], dict):
            # Already semi-structured PaperContent-like dict
            meta = manuscript["metadata"]
            raw_title = _clean_whitespace(meta.get("title", raw_title))
            raw_abstract = _clean_whitespace(meta.get("abstract", ""))
            kw_v = meta.get("keywords", [])
            raw_keywords = [k.strip() for k in (kw_v if isinstance(kw_v, list) else str(kw_v).split(",")) if str(k).strip()]
            raw_ack = _clean_whitespace(meta.get("acknowledgment", ""))
            raw_authors = meta.get("authors")
            running_left = _clean_whitespace(meta.get("running_header_left", ""))
            running_right = _clean_whitespace(meta.get("running_header_right", ""))
            raw_sections = manuscript.get("sections", [])
            raw_refs = manuscript.get("references", [])
        else:
            raw_title = _clean_whitespace(manuscript.get("title", raw_title))
            raw_abstract = _clean_whitespace(manuscript.get("abstract", ""))
            kw_val = manuscript.get("keywords", "")
            if isinstance(kw_val, list):
                raw_keywords = [_clean_whitespace(k) for k in kw_val if _clean_whitespace(k)]
            elif kw_val:
                raw_keywords = [k.strip() for k in str(kw_val).split(",") if k.strip()]
            raw_ack = _clean_whitespace(manuscript.get("acknowledgment", ""))
            raw_authors = manuscript.get("authors")
            running_left = _clean_whitespace(manuscript.get("running_header_left", ""))
            running_right = _clean_whitespace(manuscript.get("running_header_right", ""))
            raw_sections = manuscript.get("sections", []) or []
            raw_refs = manuscript.get("references", []) or manuscript.get("citations", []) or []
    else:
        raw_str = str(manuscript or "")
        # Parse markdown/HTML document by ## headings
        parts = re.split(r"(?m)^##\s+(.+)$", raw_str)
        if len(parts) > 1:
            if parts[0].strip():
                raw_title = _clean_whitespace(re.sub(r"^#\s+", "", parts[0].splitlines()[0]))
            for i in range(1, len(parts), 2):
                raw_sections.append({"title": parts[i].strip(), "content": parts[i + 1].strip() if i + 1 < len(parts) else ""})
        else:
            raw_sections = [{"title": "Introduction", "content": raw_str}]

    # Clean redundant "Optimizing Research:" artifact from workflow titles if title starts directly with topic
    if raw_title.lower().startswith("optimizing research:"):
        cleaned_t = raw_title[len("optimizing research:") :].strip()
        if len(cleaned_t) >= 12:
            raw_title = cleaned_t

    authors, has_explicit_authors = _parse_authors(raw_authors)
    if not has_explicit_authors:
        norm_warnings.append("No explicit author/affiliation records provided; placeholder author block generated.")

    extracted_refs: List[Any] = list(raw_refs)
    body_sections: List[SectionNode] = []
    appendix_sections: List[SectionNode] = []

    fig_counter = [1]
    table_counter = [1]
    eq_counter = [1]
    sec_counter = [1]
    seen_para_hashes: set = set()

    for s in raw_sections:
        stitle_raw = str(s.get("title") or s.get("heading") or "").strip()
        scontent = str(s.get("content") or "").strip()
        if not stitle_raw:
            continue

        clean_t, _ = _clean_heading_label(stitle_raw)
        lower_t = clean_t.lower()

        if lower_t == "title":
            cand = _clean_whitespace(re.sub(r"<[^>]+>", " ", scontent))
            # Prefer real concise title if metadata title was empty
            if cand and (not raw_title or raw_title == "Untitled Research Manuscript"):
                raw_title = cand
            continue

        if lower_t == "abstract":
            abs_raw, abs_ov = _strip_forbidden_overrides(scontent)
            stripped_notes.extend(abs_ov)
            abs_txt = _convert_html_inline_formatting(abs_raw)
            abs_txt = re.sub(r"^(?:abstract)\s*[:.—-]?\s*", "", abs_txt, flags=re.I).strip()
            abs_txt = _sanitize_academic_prose(_clean_whitespace(abs_txt))
            if abs_txt:
                raw_abstract = abs_txt
            continue

        if lower_t in ("keywords", "key words", "index terms"):
            kw_raw, kw_ov = _strip_forbidden_overrides(scontent)
            stripped_notes.extend(kw_ov)
            kw_txt = re.sub(r"<[^>]+>", " ", kw_raw).replace("\t", " ")
            kw_txt = re.sub(r"^(?:keywords|key words|index terms)\s*[:.—-]?\s*", "", kw_txt, flags=re.I)
            title_norm = re.sub(r"[^a-z0-9]+", " ", raw_title.lower()).strip()
            clean_kws: List[str] = []
            seen_kw: set = set()
            for k in re.split(r"[,;]", kw_txt):
                cand_k = _clean_whitespace(k).rstrip(".")
                if not cand_k:
                    continue
                cand_norm = re.sub(r"[^a-z0-9]+", " ", cand_k.lower()).strip()
                # Reject accidental insertion of the entire manuscript title into Index Terms
                if len(cand_k) > 48 and title_norm and (cand_norm in title_norm or title_norm in cand_norm):
                    continue
                if cand_norm not in seen_kw:
                    seen_kw.add(cand_norm)
                    clean_kws.append(cand_k)
            raw_keywords = clean_kws[:8]
            continue

        if lower_t in ("acknowledgment", "acknowledgments"):
            ack_raw, ack_ov = _strip_forbidden_overrides(scontent)
            stripped_notes.extend(ack_ov)
            raw_ack = _clean_whitespace(re.sub(r"<[^>]+>", " ", ack_raw))
            continue

        if lower_t in ("references", "bibliography"):
            ref_lines = re.findall(r"<li[^>]*>([\s\S]*?)</li>", scontent, flags=re.I)
            if not ref_lines:
                ref_lines = re.findall(
                    r'<p[^>]*class=["\'][^"\']*bibliography-entry[^"\']*["\'][^>]*>([\s\S]*?)</p>',
                    scontent,
                    flags=re.I,
                )
            if not ref_lines:
                plain_refs = re.sub(r"<[^>]+>", "\n", scontent)
                # Split inline `[1] ... [2] ...` entries even if HTML collapsed newlines
                split_inline = re.split(r"\s+(?=\[\d+\]\s+[A-Z])", plain_refs.strip())
                if len(split_inline) > 1:
                    ref_lines = [ln.strip() for ln in split_inline if ln.strip()]
                else:
                    ref_lines = [ln.strip() for ln in plain_refs.splitlines() if ln.strip()]
            extracted_refs.extend(ref_lines)
            continue

        is_appendix = lower_t.startswith("appendix")
        segments = _split_markdown_subsections(scontent, clean_t)
        top_level, top_title, lead_body = segments[0]

        sec_id = f"sec_{sec_counter[0]}"
        sec_counter[0] += 1

        top_blocks = _extract_blocks_from_raw(
            lead_body,
            section_title=top_title,
            fig_counter=fig_counter,
            table_counter=table_counter,
            eq_counter=eq_counter,
            seen_para_hashes=seen_para_hashes,
            stripped_notes=stripped_notes,
        )

        subsections: List[SectionNode] = []
        sub_idx = 1
        for lvl, sub_title, sub_body in segments[1:]:
            sub_blocks = _extract_blocks_from_raw(
                sub_body,
                section_title=sub_title,
                fig_counter=fig_counter,
                table_counter=table_counter,
                eq_counter=eq_counter,
                seen_para_hashes=seen_para_hashes,
                stripped_notes=stripped_notes,
            )
            sub_node = SectionNode(
                section_id=f"{sec_id}_sub_{sub_idx}",
                level=lvl,
                title=sub_title,
                blocks=sub_blocks,
            )
            sub_idx += 1
            if lvl == 3 and subsections:
                subsections[-1].subsections.append(sub_node)
            else:
                subsections.append(sub_node)

        node = SectionNode(
            section_id=sec_id,
            level=1,
            title=top_title,
            is_unnumbered=is_appendix,
            blocks=top_blocks,
            subsections=subsections,
        )
        if is_appendix:
            appendix_sections.append(node)
        else:
            body_sections.append(node)

    bib_records = deduplicate_references(extracted_refs)

    # Rewrite literal [1] citations across paragraphs cleanly to match bib_records?
    # Note: we do exact \cite{key} mapping inside latex_generator during prose rendering while also validating unresolved indices here.
    unresolved_all: set = set()
    for sec in body_sections + appendix_sections:
        for blk in sec.blocks:
            if blk.block_type == "paragraph" and blk.text and bib_records:
                _, unres = rewrite_numeric_citations_to_bibtex(blk.text, bib_records)
                unresolved_all.update(unres)
        for sub in sec.subsections:
            for blk in sub.blocks:
                if blk.block_type == "paragraph" and blk.text and bib_records:
                    _, unres = rewrite_numeric_citations_to_bibtex(blk.text, bib_records)
                    unresolved_all.update(unres)

    if unresolved_all:
        norm_warnings.append(
            f"Text cited reference indices not found in bibliography records: {sorted(unresolved_all)}"
        )

    if not body_sections:
        norm_warnings.append("Manuscript contained no body sections after normalization.")

    metadata = PaperMetadata(
        title=raw_title,
        authors=authors,
        abstract=raw_abstract,
        keywords=raw_keywords,
        acknowledgment=raw_ack,
        publication_profile=publication_profile,
        running_header_left=running_left,
        running_header_right=running_right,
        has_explicit_authors=has_explicit_authors,
    )

    return PaperContent(
        metadata=metadata,
        sections=body_sections,
        references=bib_records,
        appendix_sections=appendix_sections,
        stripped_layout_overrides=sorted(set(stripped_notes)),
        normalization_warnings=norm_warnings,
    )
