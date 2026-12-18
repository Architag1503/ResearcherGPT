"""Trusted Profile-Driven LaTeX Generator for IEEE Publications."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Dict, List, Optional, Tuple
from .bibliography_manager import render_bibtex_file, rewrite_numeric_citations_to_bibtex
from .equation_manager import render_equation_latex
from .figure_manager import render_figure_latex, resolve_local_image_asset
from .schema import AuthorInfo, BibRecord, ContentBlock, PaperContent, SectionNode
from .table_manager import render_table_latex
from .template_manager import IEEEProfile


def escape_latex_prose(text: str, *, allow_inline_math: bool = True, allow_citations: bool = True) -> str:
    """
    Safely escape untrusted prose text for LaTeX while preserving inline `$...$` math,
    Markdown bold/italic, and existing `\\cite{}` / `\\ref{}` commands cleanly.
    """
    if not text:
        return ""

    protected: Dict[str, str] = {}

    def hold(val: str) -> str:
        tok = f"ZZPROTECTED{len(protected)}ZZ"
        protected[tok] = val
        return tok

    work = str(text).replace("\t", " ")

    # Protect inline math $...$ before escaping &, _, %, ^
    if allow_inline_math:
        def hold_math(m: re.Match) -> str:
            inner = m.group(1)
            # Currency filter like $100 or $4.50 -> protect \$ so escape_latex_plain does not turn \ into \textbackslash{}
            if re.match(r"^\s*\d+(?:[.,]\d+)?\s*$", inner):
                return hold(r"\$" + inner)
            inner_clean = inner.replace("&amp;", "&").replace("&lt;", "<").replace("&gt;", ">")
            return hold(f"${inner_clean}$")

        work = re.sub(r"(?<!\\)\$([^\$\n]+?)(?<!\\)\$", hold_math, work)

    # Protect existing \cite{...}, \ref{...}, \eqref{...}, \url{...}, \emph{...}
    if allow_citations:
        work = re.sub(
            r"\\(?:cite|ref|eqref|url|textbf|textit|emph|texttt)\{[^{}]*\}",
            lambda m: hold(m.group(0)),
            work,
        )

    # Convert Markdown **bold**, *italic*, `code` safely via protected macros
    work = re.sub(r"\*\*\*([^*]+)\*\*\*", lambda m: hold(f"\\textbf{{\\textit{{{escape_latex_plain(m.group(1))}}}}}"), work)
    work = re.sub(r"\*\*([^*]+)\*\*", lambda m: hold(f"\\textbf{{{escape_latex_plain(m.group(1))}}}"), work)
    work = re.sub(r"(?<!\*)\*([^*\n]+)\*(?!\*)", lambda m: hold(f"\\textit{{{escape_latex_plain(m.group(1))}}}"), work)
    work = re.sub(r"`([^`\n]+)`", lambda m: hold(f"\\texttt{{{escape_latex_plain(m.group(1))}}}"), work)

    # Escape plain prose tokens
    work = escape_latex_plain(work)

    # Restore protected inline math & commands
    for tok, val in protected.items():
        work = work.replace(tok, val)

    return work


def escape_latex_plain(text: str) -> str:
    """Escape raw LaTeX special characters and normalize unicode glyphs cleanly."""
    if not text:
        return ""
    s = str(text).replace("\t", " ")
    # 1. Normalize typographic punctuation
    for old, new in [
        ("—", "---"),
        ("–", "--"),
        ("“", "``"),
        ("”", "''"),
        ("‘", "`"),
        ("’", "'"),
    ]:
        s = s.replace(old, new)

    # 2. Escape LaTeX metacharacters FIRST (before inserting $...$ math sequences for Unicode symbols!)
    s = s.replace("\\", r"\textbackslash{}")
    for old, new in [
        ("%", r"\%"),
        ("&", r"\&"),
        ("_", r"\_"),
        ("#", r"\#"),
        ("$", r"\$"),
        ("^", r"\textasciicircum{}"),
        ("~", r"\textasciitilde{}"),
    ]:
        s = s.replace(old, new)
    s = s.replace("<", r"\textless{}").replace(">", r"\textgreater{}")

    # 3. Map Unicode math/Greek glyphs into clean math mode AFTER escaping `$` and `\`
    for uni, tex in [
        ("×", r"$\times$"),
        ("±", r"$\pm$"),
        ("≤", r"$\le$"),
        ("≥", r"$\ge$"),
        ("≠", r"$\neq$"),
        ("≈", r"$\approx$"),
        ("→", r"$\to$"),
        ("←", r"$\leftarrow$"),
        ("∈", r"$\in$"),
        ("α", r"$\alpha$"),
        ("β", r"$\beta$"),
        ("γ", r"$\gamma$"),
        ("δ", r"$\delta$"),
        ("ϵ", r"$\epsilon$"),
        ("ε", r"$\epsilon$"),
        ("λ", r"$\lambda$"),
        ("μ", r"$\mu$"),
        ("ρ", r"$\rho$"),
        ("κ", r"$\kappa$"),
        ("τ", r"$\tau$"),
        ("ϕ", r"$\phi$"),
        ("π", r"$\pi$"),
        ("σ", r"$\sigma$"),
        ("θ", r"$\theta$"),
        ("ω", r"$\omega$"),
        ("Δ", r"$\Delta$"),
        ("Σ", r"$\Sigma$"),
        ("Ω", r"$\Omega$"),
    ]:
        s = s.replace(uni, tex)
    return re.sub(r"[ ]+", " ", s)


def _render_author_block(authors: List[AuthorInfo], author_style: str) -> str:
    if not authors:
        authors = [AuthorInfo(name="ResearcherGPT Author", affiliation="Academic Workspace")]

    if author_style == "ieee_block":
        # IEEE Conference style: \author{\IEEEauthorblockN{...}\IEEEauthorblockA{...} \and ...}
        if len(authors) <= 3:
            blocks = []
            for a in authors:
                aff_parts = [escape_latex_plain(x) for x in (a.department, a.affiliation, a.city_country) if x]
                if a.email:
                    aff_parts.append(f"Email: {escape_latex_plain(a.email)}")
                aff_tex = r"\\ ".join(aff_parts) if aff_parts else "Academic Institution"
                blocks.append(
                    f"\\IEEEauthorblockN{{{escape_latex_plain(a.name)}}}\n"
                    f"\\IEEEauthorblockA{{{aff_tex}}}"
                )
            return "\\author{\n" + "\n\\and\n".join(blocks) + "\n}"
        else:
            # Multi-author refmark pattern (>3 authors) per official bare_conf.tex L354
            aff_map: Dict[str, int] = {}
            aff_list: List[str] = []
            name_parts: List[str] = []
            for a in authors:
                aff_key = ", ".join(x for x in (a.department, a.affiliation, a.city_country) if x) or "Academic Institution"
                if aff_key not in aff_map:
                    aff_map[aff_key] = len(aff_list) + 1
                    aff_list.append(aff_key)
                ref_num = aff_map[aff_key]
                name_parts.append(f"{escape_latex_plain(a.name)}\\IEEEauthorrefmark{{{ref_num}}}")
            aff_blocks = [
                f"\\IEEEauthorblockA{{\\IEEEauthorrefmark{{{i + 1}}}{escape_latex_plain(val)}}}"
                for i, val in enumerate(aff_list)
            ]
            return "\\author{\\IEEEauthorblockN{" + ", ".join(name_parts) + "}\n" + "\n".join(aff_blocks) + "}"

    # Journal / Transactions style: \author{Name, \IEEEmembership{...}% \thanks{...}}
    name_entries: List[str] = []
    thanks_entries: List[str] = []
    for a in authors:
        n = escape_latex_plain(a.name).replace(" ", "~")
        if a.membership:
            n += f",~\\IEEEmembership{{{escape_latex_plain(a.membership)}}}"
        name_entries.append(n)
        t_parts = [escape_latex_plain(x) for x in (a.department, a.affiliation, a.city_country) if x]
        t_str = f"{escape_latex_plain(a.name)} is with {', '.join(t_parts)}" if t_parts else escape_latex_plain(a.name)
        if a.email:
            t_str += f" (e-mail: {escape_latex_plain(a.email)})"
        thanks_entries.append(f"\\thanks{{{t_str}.}}%")

    joined_names = ",\n        ".join(name_entries[:-1]) + f",~and~{name_entries[-1]}" if len(name_entries) > 1 else name_entries[0]
    return "\\author{" + joined_names + "%\n" + "\n".join(thanks_entries) + "\n}"


def _apply_ieee_drop_cap(paragraph_latex: str) -> str:
    """Wrap the first alphanumeric word cleanly in \\IEEEPARstart{C}{ontinuation} for IEEE journals."""
    m = re.match(r"^\s*([A-Za-z])([A-Za-z]+)(.*)$", paragraph_latex, flags=re.S)
    if not m:
        return paragraph_latex
    first_ch, rest_word, tail = m.group(1), m.group(2), m.group(3)
    return f"\\IEEEPARstart{{{first_ch}}}{{{rest_word}}}{tail}"


def generate_ieee_latex(
    paper: PaperContent,
    profile: IEEEProfile,
    *,
    asset_dirs: Optional[List[Path]] = None,
) -> Tuple[str, str, Dict[str, Path]]:
    """
    Generate complete trusted LaTeX document + BibTeX database string + referenced raster asset map.
    Returns (latex_source, bibtex_source, embedded_assets_dict).
    """
    doc_cls, cls_opts, _ = profile.active_class_and_options()
    author_style = profile.active_author_style()
    abs_placement = profile.active_abstract_placement()
    kw_env = profile.active_keywords_env()

    opts_str = f"[{','.join(cls_opts)}]" if cls_opts else ""
    lines: List[str] = [f"\\documentclass{opts_str}{{{doc_cls}}}"]
    if profile.allows_override_command_lockouts and doc_cls == "IEEEtran":
        lines.append(r"\IEEEoverridecommandlockouts")

    # Standard IEEEtran safe package preamble (strictly NO geometry / fontsize / margin overrides!)
    # Guard T1 fontenc for pdfLaTeX only; Tectonic/XeLaTeX handle UTF-8 fonts natively
    lines.extend(
        [
            "% ---------- Standardized IEEE Packages ----------",
            r"\ifx\XeTeXrevision\undefined\usepackage[T1]{fontenc}\fi",
            r"\usepackage{cite}",
            r"\usepackage{amsmath,amssymb,amsfonts,mathtools}",
            r"\usepackage{graphicx}",
            r"\usepackage{booktabs}",
            r"\usepackage{tabularx}",
            r"\usepackage{array}",
            r"\usepackage{url}",
            r"\usepackage{xurl}",
            r"\usepackage{xcolor}",
            r"\usepackage{tikz}",
            r"\usetikzlibrary{arrows.meta,positioning,shapes.geometric}",
            r"\usepackage{algorithm}",
            r"\usepackage{algpseudocode}",
            r"\hyphenation{op-tical net-works semi-conduc-tor}",
            r"\ifx\XeTeXrevision\undefined\else\DeclareMathSizes{9}{7}{5}{5}\DeclareMathSizes{8}{7}{5}{5}\DeclareMathSizes{7}{7}{5}{5}\DeclareMathSizes{6}{5}{5}{5}\fi",
        ]
    )

    lines.append("")
    lines.append(r"\begin{document}")
    lines.append(f"\\title{{{escape_latex_plain(paper.metadata.title)}}}")
    lines.append(_render_author_block(paper.metadata.authors, author_style))

    if profile.uses_markboth:
        hdr_left = escape_latex_plain(
            paper.metadata.running_header_left or f"IEEE Manuscript --- {profile.display_name}"
        )
        hdr_right = escape_latex_plain(
            paper.metadata.running_header_right or paper.metadata.title[:55]
        )
        lines.append(f"\\markboth{{{hdr_left}}}{{{hdr_right}}}")

    records: List[BibRecord] = paper.references

    abstract_latex = escape_latex_prose(paper.metadata.abstract or "Abstract pending author completion.")
    if records:
        abstract_latex, _ = rewrite_numeric_citations_to_bibtex(abstract_latex, records)
    keywords_latex = ", ".join(escape_latex_plain(k) for k in paper.metadata.keywords if k.strip()) or "Academic Research, IEEE"

    abs_block = [
        r"\begin{abstract}",
        abstract_latex,
        r"\end{abstract}",
        f"\\begin{{{kw_env}}}",
        keywords_latex,
        f"\\end{{{kw_env}}}",
    ]

    if abs_placement == "title_abstract_indextext":
        lines.append(r"\IEEEtitleabstractindextext{%")
        lines.extend(abs_block)
        lines.append("}")
        lines.append(r"\maketitle")
        lines.append(r"\IEEEdisplaynontitleabstractindextext")
        lines.append(r"\IEEEpeerreviewmaketitle")
    else:
        lines.append(r"\maketitle")
        lines.extend(abs_block)

    embedded_assets: Dict[str, Path] = {}

    def render_block(blk: ContentBlock, apply_dropcap: bool = False) -> str:
        if blk.block_type == "paragraph":
            txt = escape_latex_prose(blk.text)
            if records:
                txt, _ = rewrite_numeric_citations_to_bibtex(txt, records)
            if apply_dropcap:
                txt = _apply_ieee_drop_cap(txt)
            return txt
        if blk.block_type == "equation" and blk.equation:
            return render_equation_latex(blk.equation)
        if blk.block_type == "table" and blk.table:
            def _escape_table_cell(cell_txt: str) -> str:
                res = escape_latex_prose(cell_txt)
                if records:
                    res, _ = rewrite_numeric_citations_to_bibtex(res, records)
                return res
            return render_table_latex(blk.table, _escape_table_cell)
        if blk.block_type == "figure" and blk.figure:
            resolved_name = None
            if blk.figure.source_path and not blk.figure.tikz_code:
                img_path = resolve_local_image_asset(blk.figure.source_path, extra_dirs=asset_dirs)
                if img_path:
                    resolved_name = img_path.name
                    embedded_assets[resolved_name] = img_path
            return render_figure_latex(
                blk.figure,
                lambda c: escape_latex_prose(c),
                resolved_filename=resolved_name,
            )
        if blk.block_type == "algorithm":
            alg_lines = [
                r"\begin{algorithm}[!t]",
                f"\\caption{{{escape_latex_plain(blk.algorithm_title)}}}",
                r"\begin{algorithmic}[1]",
            ]
            for raw_l in blk.algorithm_body.splitlines():
                clean_l = escape_latex_plain(raw_l.strip())
                if clean_l:
                    alg_lines.append(f"\\State {clean_l}")
            alg_lines.extend([r"\end{algorithmic}", r"\end{algorithm}"])
            return "\n".join(alg_lines)
        if blk.block_type == "list" and blk.items:
            env = "enumerate" if blk.ordered_list else "itemize"
            item_tex = [f"\\begin{{{env}}}"]
            for it in blk.items:
                it_tex = escape_latex_prose(it)
                if records:
                    it_tex, _ = rewrite_numeric_citations_to_bibtex(it_tex, records)
                item_tex.append(f"  \\item {it_tex}")
            item_tex.append(f"\\end{{{env}}}")
            return "\n".join(item_tex)
        return ""

    first_intro_section_done = False

    def render_section_recursive(sec: SectionNode, is_first_section: bool) -> None:
        nonlocal first_intro_section_done
        sec_cmd = {1: "section", 2: "subsection", 3: "subsubsection"}.get(sec.level, "subsection")
        sec_title_escaped = escape_latex_plain(sec.title)
        heading_line = f"\\{sec_cmd}{{{sec_title_escaped}}}\\label{{{sec.section_id}}}"
        if sec.level == 1 and is_first_section and profile.raises_intro:
            heading_line = f"\\IEEEraisesectionheading{{{heading_line}}}"
        lines.append("")
        lines.append(heading_line)

        did_drop_cap = False
        for blk in sec.blocks:
            use_dc = (
                profile.title_drop_cap
                and is_first_section
                and not first_intro_section_done
                and not did_drop_cap
                and blk.block_type == "paragraph"
            )
            rendered = render_block(blk, apply_dropcap=use_dc)
            if use_dc and r"\IEEEPARstart" in rendered:
                did_drop_cap = True
                first_intro_section_done = True
            if rendered:
                lines.append(rendered)
                lines.append("")

        for sub in sec.subsections:
            render_section_recursive(sub, False)

    for idx, sec in enumerate(paper.sections):
        render_section_recursive(sec, is_first_section=(idx == 0))

    if paper.metadata.acknowledgment:
        lines.append("")
        lines.append(profile.acknowledgment_heading)
        lines.append(escape_latex_prose(paper.metadata.acknowledgment))

    if paper.appendix_sections:
        lines.append("")
        if len(paper.appendix_sections) == 1:
            app = paper.appendix_sections[0]
            app_title = escape_latex_plain(app.title)
            if app.title.strip().lower() in ("appendix", "appendix a"):
                lines.append(r"\appendix")
            else:
                lines.append(f"\\appendix[{app_title}]")
            lines.append(f"\\label{{{app.section_id}}}")
            for blk in app.blocks:
                rendered = render_block(blk, apply_dropcap=False)
                if rendered:
                    lines.append(rendered)
                    lines.append("")
            for sub in app.subsections:
                render_section_recursive(sub, is_first_section=False)
        else:
            lines.append(r"\appendices")
            for app in paper.appendix_sections:
                render_section_recursive(app, is_first_section=False)

    # Ensure at least one cited reference if references exist cleanly without inventing fake prose cites
    bib_text = render_bibtex_file(records) if records else ""
    if records:
        joined_body = "\n".join(lines)
        cited_keys = set(re.findall(r"\\cite\{([^}]+)\}", joined_body))
        expanded_cited = {k.strip() for group in cited_keys for k in group.split(",")}
        # If prose failed to reference entries with \cite{}, use \nocite{*}? Wait:
        # Better: only cite what's cited in prose cleanly, UNLESS zero \cite commands exist (then emit \nocite{*} so IEEEtran still compiles bibliography cleanly while validator flags uncited warnings cleanly!)
        if not expanded_cited:
            lines.append(r"\nocite{*}")
        lines.append("")
        lines.append(f"\\bibliographystyle{{{profile.bibliography_style}}}")
        lines.append(r"\bibliography{references}")

    lines.append("")
    lines.append(r"\end{document}")
    return "\n".join(lines), bib_text, embedded_assets
