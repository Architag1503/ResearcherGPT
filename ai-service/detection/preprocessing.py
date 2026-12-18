"""
Academic-aware document cleaner, structure separator, and sentence segmenter.

Solves four structural failures in the legacy pipeline:
1. Strips residual HTML/XML tags and markdown fences before detection.
2. Separates Bibliography / References sections from body prose so valid citations
   are never flagged as plagiarized or synthetic prose.
3. Identifies quoted passages ("...") and inline citations ([1], (Author, 2020))
   so properly attributed material is reported transparently rather than inflated as plagiarism.
4. Segments sentences cleanly without splitting on academic abbreviations
   (et al., Fig. 1., e.g., i.e., doi:, decimal numbers).
"""
from __future__ import annotations

import html
import re
from dataclasses import dataclass, field
from typing import List, Optional, Tuple


_ABBREV_PLACEHOLDER = "\u241e"  # Record separator sentinel for protected periods

_ACADEMIC_ABBREVS = (
    r"et\s+al",
    r"Fig",
    r"Figs",
    r"Eq",
    r"Eqs",
    r"Ref",
    r"Refs",
    r"Sec",
    r"Vol",
    r"No",
    r"pp",
    r"Dr",
    r"Prof",
    r"Mr",
    r"Ms",
    r"Mrs",
    r"vs",
    r"cf",
    r"e\.g",
    r"i\.e",
    r"etc",
    r"approx",
    r"al",
    r"Jan",
    r"Feb",
    r"Mar",
    r"Apr",
    r"Aug",
    r"Sept",
    r"Oct",
    r"Nov",
    r"Dec",
)

_ABBREV_RE = re.compile(
    r"\b(" + "|".join(_ACADEMIC_ABBREVS) + r")\.(?=\s)",
    flags=re.IGNORECASE,
)

_REF_HEADING_RE = re.compile(
    r"^\s*(?:#{1,4}\s*)?(?:\d+\.?\s*)?(references|bibliography|works\s+cited|literature\s+cited)\s*$",
    flags=re.IGNORECASE | re.MULTILINE,
)

_INLINE_CITATION_RE = re.compile(
    r"(\[\s*\d+(?:\s*[-–,]\s*\d+)*\s*\])"
    r"|(\([A-Z][A-Za-z'\-]+(?:\s+(?:et\s+al\.?|&|and)\s+[A-Z][A-Za-z'\-]+)?\s*,\s*(?:19|20)\d{2}[a-z]?(?:;\s*[A-Z][^\)]+)*\))"
)

_ATTRIBUTION_PHRASE_RE = re.compile(
    r"\b(?:according\s+to|as\s+(?:noted|shown|reported|stated|argued|demonstrated|described)\s+by|et\s+al\.?)\b",
    flags=re.IGNORECASE,
)

_QUOTE_SPAN_RE = re.compile(r'(["\u201c])([^"\u201d]{20,600})(["\u201d])')

_LATEX_BLOCK_RE = re.compile(
    r"(\$\$[\s\S]+?\$\$|\\\[[\s\S]+?\\\]|\\begin\{(?:equation|align|gather|eqnarray)\*?\}[\s\S]+?\\end\{(?:equation|align|gather|eqnarray)\*?\})"
)
_LATEX_INLINE_RE = re.compile(r"(?<!\\)\$(?!\$)([^$\n]{1,180})(?<!\\)\$|\\\(([^)]+)\\\)")

_HTML_TAG_RE = re.compile(r"<[^>]+>")
_METHODOLOGY_BOILERPLATE_RE = re.compile(
    r"\b(standard\s+cross[\-\s]validation|precision,?\s*recall,?\s*(?:and\s*)?f1[\-\s]?score|adam\s+optimizer|learning\s+rate\s+of|all\s+experiments\s+were\s+conducted|statistically\s+significant\s*\(?\s*p\s*[<≤=]\s*0\.\d+)\b",
    flags=re.IGNORECASE,
)

_NON_ASCII_SCRIPT_RE = re.compile(r"[^\x00-\x7F\u2010-\u2027\u2030-\u206f\u00a0-\u024f]")


@dataclass
class SentenceRecord:
    index: int
    section: str
    text: str
    clean_text: str
    char_start: int
    char_end: int
    word_count: int
    is_quoted: bool = False
    has_inline_citation: bool = False
    is_boilerplate: bool = False


@dataclass
class CleanedDocument:
    title: str
    raw_body_text: str
    clean_prose_text: str
    references_text: str
    extracted_references: List[str] = field(default_factory=list)
    paragraphs: List[dict] = field(default_factory=list)
    sentences: List[SentenceRecord] = field(default_factory=list)
    formulas: List[str] = field(default_factory=list)
    quote_spans: List[Tuple[int, int, str]] = field(default_factory=list)
    word_count: int = 0
    non_ascii_ratio: float = 0.0
    is_english_likely: bool = True


def strip_html_and_markup(text: str) -> str:
    if not text:
        return ""
    s = html.unescape(text)
    s = re.sub(r"<\s*(?:br|p|div|li|h[1-6]|tr)\b[^>]*>", "\n", s, flags=re.IGNORECASE)
    s = _HTML_TAG_RE.sub(" ", s)
    s = re.sub(r"```[\s\S]*?```", " ", s)
    s = re.sub(r"^#{1,6}\s+", "", s, flags=re.MULTILINE)
    s = re.sub(r"\*\*([^*]+)\*\*", r"\1", s)
    s = re.sub(r"[ \t]+", " ", s)
    s = re.sub(r"\n{3,}", "\n\n", s)
    return s.strip()


def split_body_and_references(raw_text: str) -> Tuple[str, str]:
    match = _REF_HEADING_RE.search(raw_text)
    if match:
        return raw_text[: match.start()].strip(), raw_text[match.end() :].strip()
    return raw_text.strip(), ""


def mask_latex(text: str) -> Tuple[str, List[str]]:
    formulas: List[str] = []

    def _collect(m: re.Match) -> str:
        formulas.append(m.group(0))
        return " MATH_EXPR "

    s = _LATEX_BLOCK_RE.sub(_collect, text)
    s = _LATEX_INLINE_RE.sub(_collect, s)
    return s, formulas


def segment_sentences(text: str) -> List[str]:
    if not text or not text.strip():
        return []
    protected = _ABBREV_RE.sub(lambda m: m.group(1) + _ABBREV_PLACEHOLDER, text)
    # Protect decimal numbers like 3.14 and version strings like v2.1
    protected = re.sub(r"(\d)\.(\d)", rf"\1{_ABBREV_PLACEHOLDER}\2", protected)
    # Protect initials like A. Smith
    protected = re.sub(r"\b([A-Z])\.(?=\s+[A-Z])", rf"\1{_ABBREV_PLACEHOLDER}", protected)
    # Protect doi:10.1000/xyz
    protected = re.sub(r"(doi:\s*[^\s]+)", lambda m: m.group(1).replace(".", _ABBREV_PLACEHOLDER), protected, flags=re.IGNORECASE)

    parts = re.split(r"(?<=[.!?])\s+(?=[A-Z0-9\"\u201c(])", protected)
    sentences: List[str] = []
    for part in parts:
        restored = part.replace(_ABBREV_PLACEHOLDER, ".").strip()
        if restored:
            sentences.append(restored)
    return sentences


def estimate_language_english(text: str) -> Tuple[bool, float]:
    if not text:
        return True, 0.0
    non_ascii = len(_NON_ASCII_SCRIPT_RE.findall(text))
    ratio = non_ascii / max(1, len(text))
    if ratio > 0.12:
        return False, ratio
    words = re.findall(r"\b[a-zA-Z]{2,}\b", text.lower())
    if len(words) < 15:
        return True, ratio
    common_en = {
        "the", "of", "and", "to", "in", "is", "that", "for", "with", "as",
        "on", "are", "by", "this", "we", "an", "from", "be", "which", "or",
    }
    en_hits = sum(1 for w in words if w in common_en)
    return (en_hits / len(words)) >= 0.08, ratio


def preprocess_academic_document(
    title: str = "",
    sections: Optional[List[dict]] = None,
    references: Optional[List[str]] = None,
    full_text: Optional[str] = None,
) -> CleanedDocument:
    """
    Normalizes either structured sections ([{title, content}]) or flat document text
    into a clean academic prose representation with quote, citation, and bibliography isolation.
    """
    section_items: List[Tuple[str, str]] = []
    explicit_refs = list(references or [])

    if sections:
        for sec in sections:
            sec_title = str(sec.get("title") or "Body").strip()
            sec_content = strip_html_and_markup(str(sec.get("content") or ""))
            if not sec_content:
                continue
            if re.match(r"^(references|bibliography|works\s+cited)$", sec_title, re.IGNORECASE):
                explicit_refs.extend([ln.strip() for ln in sec_content.splitlines() if ln.strip()])
                continue
            body_part, ref_tail = split_body_and_references(sec_content)
            if ref_tail:
                explicit_refs.extend([ln.strip() for ln in ref_tail.splitlines() if ln.strip()])
            if body_part:
                section_items.append((sec_title, body_part))
    elif full_text:
        cleaned = strip_html_and_markup(full_text)
        body_part, ref_tail = split_body_and_references(cleaned)
        if ref_tail:
            explicit_refs.extend([ln.strip() for ln in ref_tail.splitlines() if ln.strip()])
        if body_part:
            section_items.append(("Body", body_part))

    raw_body = "\n\n".join(content for _, content in section_items).strip()
    formulas_all: List[str] = []
    paragraphs: List[dict] = []
    sentences_out: List[SentenceRecord] = []
    quote_spans: List[Tuple[int, int, str]] = []

    cursor = 0
    prose_parts: List[str] = []
    sent_idx = 0

    for sec_title, sec_text in section_items:
        raw_paras = [p.strip() for p in re.split(r"\n\s*\n+", sec_text) if p.strip()]
        if not raw_paras and sec_text.strip():
            raw_paras = [sec_text.strip()]
        for p_idx, raw_p in enumerate(raw_paras):
            masked_p, formulas = mask_latex(raw_p)
            formulas_all.extend(formulas)
            clean_p = re.sub(r"\s+", " ", masked_p).strip()
            if not clean_p:
                continue
            paragraphs.append({
                "section": sec_title,
                "paragraph_index": p_idx,
                "text": clean_p,
                "word_count": len(clean_p.split()),
            })
            prose_parts.append(clean_p)

            # Collect quotation character spans within paragraph
            para_quotes = []
            for qm in _QUOTE_SPAN_RE.finditer(raw_p):
                para_quotes.append(qm.group(2).strip())
                quote_spans.append((cursor + qm.start(), cursor + qm.end(), qm.group(2).strip()))

            for sent in segment_sentences(clean_p):
                wc = len(sent.split())
                if wc < 4:
                    # Keep CJK/unspaced non-ASCII sentences for downstream language detection
                    if len(_NON_ASCII_SCRIPT_RE.findall(sent)) < 8:
                        continue
                is_quoted = bool(_QUOTE_SPAN_RE.search(sent)) or any(
                    len(q) >= 20 and q[:25] in sent for q in para_quotes
                )
                has_cit = bool(_INLINE_CITATION_RE.search(sent) or _ATTRIBUTION_PHRASE_RE.search(sent))
                is_boiler = bool(_METHODOLOGY_BOILERPLATE_RE.search(sent))
                sent_no_math = re.sub(r"\bMATH_EXPR\b", "", sent).strip()
                sent_no_math = re.sub(r"\s+", " ", sent_no_math)

                char_start = cursor
                char_end = cursor + len(sent)
                sentences_out.append(SentenceRecord(
                    index=sent_idx,
                    section=sec_title,
                    text=sent,
                    clean_text=sent_no_math,
                    char_start=char_start,
                    char_end=char_end,
                    word_count=wc,
                    is_quoted=is_quoted,
                    has_inline_citation=has_cit,
                    is_boilerplate=is_boiler,
                ))
                sent_idx += 1
                cursor = char_end + 1

    clean_prose = "\n\n".join(prose_parts).strip()
    is_en, non_ascii_ratio = estimate_language_english(clean_prose)
    words = clean_prose.split()

    return CleanedDocument(
        title=strip_html_and_markup(title),
        raw_body_text=raw_body,
        clean_prose_text=clean_prose,
        references_text="\n".join(explicit_refs),
        extracted_references=explicit_refs,
        paragraphs=paragraphs,
        sentences=sentences_out,
        formulas=formulas_all,
        quote_spans=quote_spans,
        word_count=len(words),
        non_ascii_ratio=non_ascii_ratio,
        is_english_likely=is_en,
    )
