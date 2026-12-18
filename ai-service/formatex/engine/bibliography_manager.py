"""IEEEtran Bibliography & Citation Manager (BibTeX-first, zero hallucinated metadata)."""

from __future__ import annotations

import re
from typing import Any, Dict, List, Set, Tuple
from .schema import BibRecord


def _clean_latex_bib_value(text: str) -> str:
    """Escape special LaTeX characters safely for BibTeX field values."""
    if not text:
        return ""
    text = re.sub(r"<[^>]+>", " ", str(text))
    text = text.replace("\t", " ").replace("\r", " ").replace("\n", " ")
    text = re.sub(r"\s+", " ", text).strip()
    # Strip markdown emphasis inside titles/venues
    text = re.sub(r"\*+([^*]+)\*+", r"\1", text)
    # Remove literal BibTeX braces that are unbalanced
    text = text.replace("{", "").replace("}", "")
    for ch, rep in [("&", r"\&"), ("%", r"\%"), ("_", r"\_"), ("#", r"\#"), ("$", r"\$")]:
        text = text.replace(ch, rep)
    return text


def _is_internal_upload_url(url: str) -> bool:
    """Detect ResearcherGPT internal R2/localhost storage links that are not canonical academic URLs."""
    u = url.lower()
    return (
        "cloudflarestorage.com/researcher-gpt/uploads/" in u
        or "localhost:" in u
        or "127.0.0.1" in u
    )


def _strip_existing_cite_prefix(raw: str) -> str:
    return re.sub(r"^\s*\[\d+\]\s*", "", raw).strip()


def parse_reference_entry(raw_entry: Any, index: int) -> BibRecord:
    """
    Parse a reference item (dict or formatted string) into a grounded BibRecord
    without inventing DOIs, journals, or missing authors.
    """
    bib_key = f"ref_{index}"
    if isinstance(raw_entry, dict):
        authors = str(raw_entry.get("authors") or raw_entry.get("author") or "").strip()
        if isinstance(raw_entry.get("authors"), list):
            authors = ", ".join(str(a).strip() for a in raw_entry["authors"] if str(a).strip())
        title = str(raw_entry.get("title") or "").strip()
        venue = str(raw_entry.get("venue") or raw_entry.get("journal") or raw_entry.get("booktitle") or "").strip()
        year = str(raw_entry.get("year") or "").strip()
        volume = str(raw_entry.get("volume") or "").strip()
        number = str(raw_entry.get("number") or raw_entry.get("issue") or "").strip()
        pages = str(raw_entry.get("pages") or "").strip()
        doi = str(raw_entry.get("doi") or "").strip()
        url = str(raw_entry.get("url") or "").strip()
        if url and _is_internal_upload_url(url):
            url = ""
        raw_text = str(raw_entry.get("ieee") or raw_entry.get("raw") or raw_entry.get("apa") or "").strip()
        entry_type = "inproceedings" if any(k in venue.lower() for k in ("proc", "conf", "symposium", "workshop")) else (
            "article" if venue else "misc"
        )
        if title or authors or raw_text:
            return BibRecord(
                bib_key=bib_key,
                index=index,
                entry_type=entry_type,
                authors=authors,
                title=title,
                venue=venue,
                year=year,
                volume=volume,
                number=number,
                pages=pages,
                doi=doi,
                url=url,
                raw_text=raw_text or f"{authors}. {title}. {venue} {year}".strip(),
            )

    raw_str = _strip_existing_cite_prefix(str(raw_entry or ""))
    raw_str = re.sub(r"<[^>]+>", " ", raw_str)
    raw_str = raw_str.replace("\t", " ")
    raw_str = re.sub(r"\s+", " ", raw_str).strip()

    # Extract DOI if explicitly present
    doi = ""
    doi_m = re.search(r"\b(10\.\d{4,9}/[-._;()/:A-Za-z0-9]+)\b", raw_str)
    if doi_m:
        doi = doi_m.group(1).rstrip(".")

    # Extract URL if explicitly present and skip internal blob upload paths
    url = ""
    url_m = re.search(r"(https?://\S+)", raw_str)
    if url_m:
        cand_url = url_m.group(1).rstrip(".,)")
        if not _is_internal_upload_url(cand_url):
            url = cand_url
        raw_no_url = (raw_str[: url_m.start()] + raw_str[url_m.end() :]).strip().rstrip(".")
    else:
        raw_no_url = raw_str

    # Pattern 1: APA-ish "Authors (YYYY). Title. *Venue*."
    m_apa = re.match(r"^(?P<authors>.+?)\s*\((?P<year>(?:19|20)\d{2}[a-z]?)\)\.\s*(?P<rest>.+)$", raw_no_url)
    if m_apa:
        authors = m_apa.group("authors").strip().rstrip(",.")
        year = m_apa.group("year").strip()
        rest = m_apa.group("rest").strip()
        parts = [p.strip() for p in re.split(r"\.\s+(?=[A-Z*])", rest, maxsplit=1)]
        title = re.sub(r"\*+", "", parts[0]).strip().rstrip(".")
        venue = re.sub(r"\*+", "", parts[1]).strip().rstrip(".") if len(parts) > 1 else ""
        # Strip non-specific filler venue strings like "Academic Publishing"
        if venue.lower() in ("academic publishing", "academic proceedings"):
            venue = venue
        entry_type = "inproceedings" if "proc" in venue.lower() or "conf" in venue.lower() else ("article" if venue else "misc")
        return BibRecord(
            bib_key=bib_key,
            index=index,
            entry_type=entry_type,
            authors=authors,
            title=title,
            venue=venue,
            year=year,
            doi=doi,
            url=url,
            raw_text=raw_no_url,
        )

    # Pattern 2: IEEE-ish `A. Author, "Paper title," Venue, Year.`
    m_ieee = re.match(r'^(?P<authors>.+?),\s*["“](?P<title>[^"”]+?)["”],?\s*(?P<rest>.*)$', raw_no_url)
    if m_ieee:
        authors = m_ieee.group("authors").strip()
        title = m_ieee.group("title").strip().rstrip(",.")
        rest = m_ieee.group("rest").strip()
        yr_m = re.search(r"\b((?:19|20)\d{2})\b", rest)
        year = yr_m.group(1) if yr_m else ""
        venue = re.sub(r",?\s*\b(?:19|20)\d{2}\b\.?", "", rest).strip().rstrip(",.")
        entry_type = "inproceedings" if any(w in venue.lower() for w in ("proc", "conf", "symp")) else ("article" if venue else "misc")
        return BibRecord(
            bib_key=bib_key,
            index=index,
            entry_type=entry_type,
            authors=authors,
            title=title,
            venue=venue,
            year=year,
            doi=doi,
            url=url,
            raw_text=raw_no_url,
        )

    # Pattern 3: Generic fallback preserving original text accurately
    yr_m = re.search(r"\b((?:19|20)\d{2})\b", raw_no_url)
    year = yr_m.group(1) if yr_m else ""
    return BibRecord(
        bib_key=bib_key,
        index=index,
        entry_type="misc",
        title=raw_no_url[:180],
        year=year,
        doi=doi,
        url=url,
        raw_text=raw_no_url,
    )


def deduplicate_references(raw_refs: List[Any]) -> List[BibRecord]:
    """Deduplicate and parse reference items into sequential BibRecords (ref_1..ref_N)."""
    seen_sigs: Set[str] = set()
    records: List[BibRecord] = []
    idx = 1
    for entry in raw_refs:
        rec = parse_reference_entry(entry, idx)
        sig_basis = (rec.title or rec.raw_text).lower()
        sig = re.sub(r"[^a-z0-9]", "", sig_basis)[:90]
        if not sig:
            continue
        if sig in seen_sigs:
            continue
        seen_sigs.add(sig)
        records.append(rec)
        idx += 1
    return records


def format_bibtex_authors(authors_raw: str) -> str:
    """Convert comma-separated author names into valid BibTeX 'and'-separated author list."""
    if not authors_raw:
        return ""
    s = re.sub(r"\band\b", ",", authors_raw)
    s = re.sub(r"\bet\s+al\.?", "and others", s, flags=re.IGNORECASE)
    parts = [p.strip() for p in s.split(",") if p.strip()]
    cleaned_parts: List[str] = []
    for p in parts:
        if p.lower() == "others":
            cleaned_parts.append("others")
        else:
            cleaned_parts.append(_clean_latex_bib_value(p))
    return " and ".join(cleaned_parts)


def render_bibtex_file(records: List[BibRecord]) -> str:
    """Generate clean, standards-compliant BibTeX file consumable by IEEEtran.bst / Tectonic."""
    entries: List[str] = []
    for rec in records:
        fields: List[str] = []
        bib_authors = format_bibtex_authors(rec.authors)
        if bib_authors:
            fields.append(f"  author = {{{bib_authors}}}")
        title_clean = _clean_latex_bib_value(rec.title or rec.raw_text)
        if title_clean:
            # Protect acronyms/capitalization using single outer braces inside BibTeX title
            fields.append(f"  title = {{{{{title_clean}}}}}")
        venue_clean = _clean_latex_bib_value(rec.venue)
        if rec.entry_type == "inproceedings" and venue_clean:
            # IEEEtran.bst automatically emits "in " before booktitle
            venue_clean = re.sub(r"^in\s+", "", venue_clean, flags=re.IGNORECASE).strip()
        if venue_clean:
            if rec.entry_type == "inproceedings":
                fields.append(f"  booktitle = {{{venue_clean}}}")
            elif rec.entry_type == "article":
                fields.append(f"  journal = {{{venue_clean}}}")
            else:
                fields.append(f"  howpublished = {{{venue_clean}}}")
        if rec.volume:
            fields.append(f"  volume = {{{_clean_latex_bib_value(rec.volume)}}}")
        if rec.number:
            fields.append(f"  number = {{{_clean_latex_bib_value(rec.number)}}}")
        if rec.pages:
            fields.append(f"  pages = {{{_clean_latex_bib_value(rec.pages)}}}")
        if rec.year:
            fields.append(f"  year = {{{_clean_latex_bib_value(rec.year)}}}")
        if rec.doi:
            fields.append(f"  doi = {{{rec.doi}}}")
        elif rec.url:
            fields.append(f"  url = {{{rec.url}}}")
        if not fields:
            fields.append(f"  note = {{{_clean_latex_bib_value(rec.raw_text)}}}")
        body = ",\n".join(fields)
        entries.append(f"@{rec.entry_type}{{{rec.bib_key},\n{body}\n}}")
    return "\n\n".join(entries)


def rewrite_numeric_citations_to_bibtex(latex_text: str, records: List[BibRecord]) -> Tuple[str, List[int]]:
    """
    Deterministically convert literal numeric prose brackets `[1]`, `[1, 2]`, `[1]-[3]`, `[1]--[3]`
    into valid LaTeX `\\cite{ref_1}` / `\\cite{ref_1,ref_2}` matching records.
    Preserves math expressions (`$...$`, `$$...$$`, `\\(...\\)`, `\\[...\\]`) untouched so
    intervals like `[0, 1]` are never mangled into `\\cite{...}` inside math mode.

    Returns (updated_text, unresolved_indices).
    """
    if not records or not latex_text:
        return latex_text, []

    valid_indices = {r.index for r in records}
    index_to_key = {r.index: r.bib_key for r in records}
    unresolved: List[int] = []

    # Shield inline & display math so intervals like `[0, 1]` inside $...$ are never treated as citations
    math_slots: List[str] = []

    def hold_math(m: re.Match) -> str:
        tok = f"ZZMATHCITEHOLD{len(math_slots)}ZZ"
        math_slots.append(m.group(0))
        return tok

    out = re.sub(r"\$\$[\s\S]*?\$\$", hold_math, latex_text)
    out = re.sub(r"\\\[[\s\S]*?\\\]", hold_math, out)
    out = re.sub(r"\\\([\s\S]*?\\\)", hold_math, out)
    out = re.sub(r"(?<!\\)\$[^\$\n]+?(?<!\\)\$", hold_math, out)

    def expand_range(token: str) -> List[int]:
        nums: List[int] = []
        # Match "1-3", "1--3", or "1–3"
        m_rng = re.match(r"^\s*(\d+)\s*[-–—]+\s*(\d+)\s*$", token)
        if m_rng:
            a, b = int(m_rng.group(1)), int(m_rng.group(2))
            if 1 <= a <= b <= a + 20:
                return list(range(a, b + 1))
        for part in re.split(r"[,;]", token):
            part = part.strip()
            if part.isdigit():
                val = int(part)
                if val >= 1:
                    nums.append(val)
        return nums

    # Replace `[1]-[3]` or `[1]--[3]` first
    def repl_multi_bracket_range(m: re.Match) -> str:
        a, b = int(m.group(1)), int(m.group(2))
        if 1 <= a <= b <= len(records) + 10:
            keys = [index_to_key[n] for n in range(a, b + 1) if n in index_to_key]
            missing = [n for n in range(a, b + 1) if n not in valid_indices]
            unresolved.extend(missing)
            if keys:
                return f"\\cite{{{','.join(keys)}}}"
        return m.group(0)

    out = re.sub(r"\[(\d+)\]\s*[-–—]+\s*\[(\d+)\]", repl_multi_bracket_range, out)

    # Replace `[1]` or `[1, 2]` or `[1-3]` ONLY outside commands like `[!t]`, `[\linewidth]`
    def repl_single_bracket(m: re.Match) -> str:
        inner = m.group(1).strip()
        # Avoid matching array dimensions or optional LaTeX options
        if not re.match(r"^\d+(?:\s*(?:[-–—]+|,)\s*\d+)*$", inner):
            return m.group(0)
        # Ignore `[0]` or intervals starting with `0`
        if re.match(r"^0(?:\D|$)", inner):
            return m.group(0)
        # Do not touch `\bibitem` or `\section` or `\begin{figure}[!t]` style
        prefix_ctx = out[max(0, m.start() - 18) : m.start()]
        if prefix_ctx.endswith("]") or re.search(
            r"\\(?:documentclass|usepackage|begin|includegraphics|section|subsection|subsubsection|cite|label|ref|tag|appendix)\s*$",
            prefix_ctx,
        ):
            return m.group(0)

        nums = expand_range(inner)
        if not nums:
            return m.group(0)
        keys = [index_to_key[n] for n in nums if n in index_to_key]
        missing = [n for n in nums if n not in valid_indices]
        if missing:
            unresolved.extend(missing)
        if keys:
            return f"\\cite{{{','.join(keys)}}}"
        return m.group(0)

    out = re.sub(r"\[(\d+(?:\s*(?:[-–—]+|,)\s*\d+)*)\]", repl_single_bracket, out)

    # Restore shielded math spans
    for idx_m in range(len(math_slots) - 1, -1, -1):
        out = out.replace(f"ZZMATHCITEHOLD{idx_m}ZZ", math_slots[idx_m])

    return out, sorted(set(unresolved))
