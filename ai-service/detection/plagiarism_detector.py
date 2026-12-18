"""
Academic Plagiarism & Source Attribution Engine (Engine B).

Implements a four-layer evidence-backed pipeline:
1. Firewall: separates Bibliography, LaTeX math, Quotations ("..."), Inline Citations
   ([1], (Author, 2020)), and Standard Methodological Boilerplate before scoring.
2. Exact & Patchwriting Matcher: normalized k-shingles + Winnowing fingerprints +
   longest common contiguous/LCS token spans (>= 8 matched tokens or high shingle overlap).
3. Neural Paraphrase Verifier: fast Bi-Encoder candidate retrieval (`all-MiniLM-L6-v2`)
   followed by Cross-Encoder semantic/NLI verification so shared academic topic words
   are never confused with paraphrased plagiarism.
4. Interval-Merged Token-Coverage Aggregation: computes disjoint token-weighted
   percentages so overlapping spans across multiple sources or detection layers
   are NEVER double-counted.
"""
from __future__ import annotations

import concurrent.futures
import logging
import re
import time
import urllib.parse
import xml.etree.ElementTree as ET
import zlib
from dataclasses import dataclass, field
from functools import lru_cache
from typing import Any, Dict, List, Optional, Set, Tuple

import numpy as np
import requests
from sentence_transformers import CrossEncoder, SentenceTransformer

from .preprocessing import CleanedDocument, SentenceRecord, preprocess_academic_document

logger = logging.getLogger(__name__)

_WORD_NORM_RE = re.compile(r"[a-z0-9]+")


def _norm_tokens(text: str) -> List[str]:
    return _WORD_NORM_RE.findall(text.lower())


def _winnow_hashes(tokens: List[str], k: int = 5, w: int = 4) -> Set[int]:
    if len(tokens) < k:
        return set()
    shingles = [
        zlib.crc32(" ".join(tokens[i : i + k]).encode("utf-8"))
        for i in range(len(tokens) - k + 1)
    ]
    if len(shingles) <= w:
        return set(shingles)
    fps: Set[int] = set()
    for i in range(len(shingles) - w + 1):
        fps.add(min(shingles[i : i + w]))
    return fps


def _contiguous_and_lcs_span(q_tokens: List[str], s_tokens: List[str]) -> Tuple[int, int, int, int]:
    """
    Finds longest contiguous matching block and LCS token count between normalized
    query sentence tokens and source sentence tokens.
    Returns (max_contiguous, lcs_len, span_start_idx, span_end_idx).
    """
    m, n = len(q_tokens), len(s_tokens)
    if m == 0 or n == 0:
        return 0, 0, 0, 0

    # DP for longest common substring (contiguous block) -> gives exact span indices in query
    max_contig = 0
    end_idx = 0
    prev = [0] * (n + 1)
    for i in range(1, m + 1):
        curr = [0] * (n + 1)
        qi = q_tokens[i - 1]
        for j in range(1, n + 1):
            if qi == s_tokens[j - 1]:
                val = prev[j - 1] + 1
                curr[j] = val
                if val > max_contig:
                    max_contig = val
                    end_idx = i
        prev = curr

    # DP for subsequence LCS (captures patchwriting with minor deletions/substitutions)
    lcs_prev = [0] * (n + 1)
    for i in range(1, m + 1):
        lcs_curr = [0] * (n + 1)
        qi = q_tokens[i - 1]
        for j in range(1, n + 1):
            if qi == s_tokens[j - 1]:
                lcs_curr[j] = lcs_prev[j - 1] + 1
            else:
                lcs_curr[j] = lcs_curr[j - 1] if lcs_curr[j - 1] >= lcs_prev[j] else lcs_prev[j]
        lcs_prev = lcs_curr
    lcs_len = lcs_prev[n]
    span_start = max(0, end_idx - max_contig)
    span_end = max(span_start, end_idx)
    return max_contig, lcs_len, span_start, span_end


def _merge_intervals(intervals: List[Tuple[int, int]]) -> List[Tuple[int, int]]:
    if not intervals:
        return []
    ordered = sorted(intervals, key=lambda x: (x[0], x[1]))
    merged: List[Tuple[int, int]] = [ordered[0]]
    for st, en in ordered[1:]:
        last_st, last_en = merged[-1]
        if st <= last_en:
            merged[-1] = (last_st, max(last_en, en))
        else:
            merged.append((st, en))
    return merged


def _covered_token_count(intervals: List[Tuple[int, int]]) -> int:
    return sum(max(0, en - st) for st, en in _merge_intervals(intervals))


def _resolve_local_or_hub(model_name: str) -> str:
    try:
        from huggingface_hub import snapshot_download
        return snapshot_download(model_name, local_files_only=True)
    except Exception:
        return model_name


@lru_cache(maxsize=2)
def _load_bi_encoder(model_name: str = "sentence-transformers/all-MiniLM-L6-v2") -> SentenceTransformer:
    return SentenceTransformer(_resolve_local_or_hub(model_name))


@lru_cache(maxsize=2)
def _load_cross_encoder(model_name: str = "cross-encoder/nli-deberta-v3-small") -> CrossEncoder:
    return CrossEncoder(_resolve_local_or_hub(model_name))


def _find_entailment_idx(model: CrossEncoder) -> int:
    id2label = getattr(model.model.config, "id2label", {}) or {}
    for k, v in id2label.items():
        if "entail" in str(v).lower():
            return int(k)
    return 1


@dataclass
class SourceSegment:
    source_id: str
    title: str
    authors: List[str]
    year: Optional[int]
    doi: str
    url: str
    sentence: str
    tokens: List[str] = field(default_factory=list)
    hashes: Set[int] = field(default_factory=set)


def _reconstruct_openalex_abstract(inv: Optional[Dict[str, List[int]]]) -> str:
    if not inv:
        return ""
    words = []
    for w, positions in inv.items():
        for pos in positions:
            words.append((pos, w))
    words.sort(key=lambda x: x[0])
    return " ".join(w for _, w in words)


def _strip_tags(text: str) -> str:
    return re.sub(r"<[^>]+>", " ", text or "").strip()


class MultiProviderSourceRetriever:
    """
    Retrieves candidate scholarly sources across OpenAlex, Crossref, Semantic Scholar,
    and arXiv using queries stratified across sections rather than only longest sentences.
    Includes a bounded in-memory query cache to minimize repeat API latency.
    """

    def __init__(self, timeout_s: float = 6.0):
        self.timeout_s = timeout_s
        self._cache: Dict[str, List[Dict[str, Any]]] = {}

    def _query_openalex(self, q: str) -> List[Dict[str, Any]]:
        res = requests.get(
            "https://api.openalex.org/works",
            params={"search": q[:180], "per_page": 6, "select": "id,doi,title,publication_year,abstract_inverted_index,authorships"},
            headers={"User-Agent": "ResearcherGPT-Integrity/2.0"},
            timeout=self.timeout_s,
        )
        if res.status_code != 200:
            return []
        out = []
        for w in res.json().get("results", []):
            abs_txt = _reconstruct_openalex_abstract(w.get("abstract_inverted_index"))
            if not abs_txt:
                continue
            authors = [(a.get("author") or {}).get("display_name", "") for a in (w.get("authorships") or [])[:4]]
            doi = w.get("doi") or ""
            out.append({
                "source_id": str(w.get("id") or w.get("title") or "openalex"),
                "title": w.get("title") or "Untitled OpenAlex Work",
                "authors": [a for a in authors if a],
                "year": w.get("publication_year"),
                "doi": doi,
                "url": doi if str(doi).startswith("http") else str(w.get("id") or ""),
                "text": abs_txt,
                "provider": "openalex",
            })
        return out

    def _query_crossref(self, q: str) -> List[Dict[str, Any]]:
        res = requests.get(
            "https://api.crossref.org/works",
            params={"query.bibliographic": q[:180], "rows": 5, "select": "DOI,title,author,published-print,abstract,URL"},
            headers={"User-Agent": "ResearcherGPT-Integrity/2.0 (mailto:researchergpt@example.org)"},
            timeout=self.timeout_s,
        )
        if res.status_code != 200:
            return []
        out = []
        for item in res.json().get("message", {}).get("items", []):
            abs_txt = _strip_tags(item.get("abstract") or "")
            if len(abs_txt.split()) < 15:
                continue
            titles = item.get("title") or ["Untitled Crossref Work"]
            authors = [f"{a.get('given', '')} {a.get('family', '')}".strip() for a in (item.get("author") or [])[:4]]
            yr = None
            dp = ((item.get("published-print") or {}).get("date-parts") or [[]])[0]
            if dp:
                yr = dp[0]
            doi = item.get("DOI") or ""
            out.append({
                "source_id": f"cr_{doi or titles[0]}",
                "title": titles[0],
                "authors": [a for a in authors if a],
                "year": yr,
                "doi": f"https://doi.org/{doi}" if doi else "",
                "url": item.get("URL") or (f"https://doi.org/{doi}" if doi else ""),
                "text": abs_txt,
                "provider": "crossref",
            })
        return out

    def _query_semantic_scholar(self, q: str) -> List[Dict[str, Any]]:
        res = requests.get(
            "https://api.semanticscholar.org/graph/v1/paper/search",
            params={"query": q[:160], "limit": 5, "fields": "paperId,title,authors,year,externalIds,url,abstract"},
            timeout=self.timeout_s,
        )
        if res.status_code != 200:
            return []
        out = []
        for item in res.json().get("data", []):
            abs_txt = (item.get("abstract") or "").strip()
            if len(abs_txt.split()) < 15:
                continue
            ext = item.get("externalIds") or {}
            doi = ext.get("DOI") or ""
            out.append({
                "source_id": f"s2_{item.get('paperId', '')}",
                "title": item.get("title") or "Untitled Semantic Scholar Work",
                "authors": [a.get("name", "") for a in (item.get("authors") or [])[:4] if a.get("name")],
                "year": item.get("year"),
                "doi": f"https://doi.org/{doi}" if doi else "",
                "url": item.get("url") or "",
                "text": abs_txt,
                "provider": "semantic_scholar",
            })
        return out

    def _query_arxiv(self, q: str) -> List[Dict[str, Any]]:
        encoded = urllib.parse.quote_plus(q[:120])
        res = requests.get(
            f"http://export.arxiv.org/api/query?search_query=all:{encoded}&start=0&max_results=5",
            timeout=self.timeout_s,
        )
        if res.status_code != 200:
            return []
        out = []
        try:
            root = ET.fromstring(res.text)
            ns = {"atom": "http://www.w3.org/2005/Atom"}
            for entry in root.findall("atom:entry", ns):
                title = (entry.findtext("atom:title", "", ns) or "").strip()
                summary = (entry.findtext("atom:summary", "", ns) or "").strip()
                if len(summary.split()) < 15:
                    continue
                authors = [a.findtext("atom:name", "", ns) or "" for a in entry.findall("atom:author", ns)[:4]]
                link = entry.findtext("atom:id", "", ns) or ""
                pub = entry.findtext("atom:published", "", ns) or ""
                yr = int(pub[:4]) if pub[:4].isdigit() else None
                out.append({
                    "source_id": f"arxiv_{link or title}",
                    "title": re.sub(r"\s+", " ", title),
                    "authors": [a for a in authors if a],
                    "year": yr,
                    "doi": "",
                    "url": link,
                    "text": re.sub(r"\s+", " ", summary),
                    "provider": "arxiv",
                })
        except Exception:
            return []
        return out

    def discover(self, doc: CleanedDocument) -> List[Dict[str, Any]]:
        # Pick up to 6 diverse probe queries spaced uniformly across the document + title
        queries: List[str] = []
        if doc.title and len(doc.title.split()) >= 3:
            queries.append(doc.title)
        non_boiler = [s for s in doc.sentences if not s.is_boilerplate and s.word_count >= 8]
        if non_boiler:
            step = max(1, len(non_boiler) // 5)
            for idx in range(0, len(non_boiler), step):
                if len(queries) >= 6:
                    break
                queries.append(" ".join(_norm_tokens(non_boiler[idx].clean_text)[:14]))

        if not queries:
            return []

        dedup: Dict[str, Dict[str, Any]] = {}
        tasks = []
        with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
            for q_idx, q in enumerate(queries):
                if q in self._cache:
                    for src in self._cache[q]:
                        dedup[src["source_id"]] = src
                    continue
                tasks.append((q, pool.submit(self._query_openalex, q)))
                if q_idx < 3:
                    tasks.append((q, pool.submit(self._query_crossref, q)))
                    tasks.append((q, pool.submit(self._query_arxiv, q)))
                if q_idx < 2:
                    tasks.append((q, pool.submit(self._query_semantic_scholar, q)))

            for q, fut in tasks:
                try:
                    items = fut.result(timeout=self.timeout_s + 1.0)
                    self._cache.setdefault(q, []).extend(items)
                    for src in items:
                        key = re.sub(r"\W+", "", src["title"].lower())[:80] or src["source_id"]
                        dedup[key] = src
                except Exception as exc:
                    logger.debug("External source query failed for %r: %s", q, exc)
        return list(dedup.values())


class PlagiarismDetector:
    """
    Production Academic Plagiarism & Source Attribution Engine.
    """

    def __init__(
        self,
        bi_encoder_name: str = "sentence-transformers/all-MiniLM-L6-v2",
        cross_encoder_name: str = "cross-encoder/nli-deberta-v3-small",
        bi_retrieval_threshold: float = 0.65,
        cross_paraphrase_threshold: float = 0.80,
    ):
        self.bi_encoder_name = bi_encoder_name
        self.cross_encoder_name = cross_encoder_name
        self.bi_retrieval_threshold = bi_retrieval_threshold
        self.cross_paraphrase_threshold = cross_paraphrase_threshold
        self._retriever = MultiProviderSourceRetriever()
        self._emb_cache: Dict[str, np.ndarray] = {}

    def _encode_sentences_cached(self, bi: SentenceTransformer, texts: List[str]) -> np.ndarray:
        if not texts:
            return np.zeros((0, 384), dtype=np.float32)
        missing = [t for t in dict.fromkeys(texts) if t not in self._emb_cache]
        if missing:
            vecs = bi.encode(missing, normalize_embeddings=True, batch_size=32, show_progress_bar=False)
            for txt, vec in zip(missing, vecs):
                if len(self._emb_cache) >= 8000:
                    # Simple bounded cache eviction
                    self._emb_cache.clear()
                self._emb_cache[txt] = vec
        return np.vstack([self._emb_cache[t] for t in texts])

    def _build_source_segments(
        self,
        local_sources: List[Dict[str, Any]],
        external_sources: List[Dict[str, Any]],
    ) -> List[SourceSegment]:
        segments: List[SourceSegment] = []
        seen_src_sent: Set[Tuple[str, str]] = set()
        for src in list(local_sources) + list(external_sources):
            src_id = str(src.get("source_id") or src.get("title") or "unknown")
            title = str(src.get("title") or "Untitled Source")
            authors = list(src.get("authors") or [])
            year = src.get("year")
            doi = str(src.get("doi") or "")
            url = str(src.get("url") or doi or "")
            content = str(src.get("text") or src.get("content") or "")
            if not content:
                continue
            parsed_src = preprocess_academic_document(title=title, full_text=content)
            for srec in parsed_src.sentences:
                if srec.word_count < 6:
                    continue
                norm_key = (src_id, " ".join(_norm_tokens(srec.clean_text)[:12]))
                if norm_key in seen_src_sent:
                    continue
                seen_src_sent.add(norm_key)
                toks = _norm_tokens(srec.clean_text)
                segments.append(SourceSegment(
                    source_id=src_id,
                    title=title,
                    authors=authors,
                    year=year,
                    doi=doi,
                    url=url,
                    sentence=srec.clean_text,
                    tokens=toks,
                    hashes=_winnow_hashes(toks, k=5, w=4),
                ))
        return segments

    def analyze(
        self,
        title: str = "",
        sections: Optional[List[dict]] = None,
        references: Optional[List[str]] = None,
        full_text: Optional[str] = None,
        local_sources: Optional[List[Dict[str, Any]]] = None,
        enable_external_lookup: bool = True,
    ) -> Dict[str, Any]:
        t0 = time.perf_counter()
        doc = preprocess_academic_document(
            title=title,
            sections=sections,
            references=references,
            full_text=full_text,
        )

        external_sources = self._retriever.discover(doc) if enable_external_lookup else []
        segments = self._build_source_segments(local_sources or [], external_sources)

        if not doc.sentences or not segments:
            elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)
            return {
                "model_versions": {
                    "bi_encoder": self.bi_encoder_name,
                    "cross_encoder": self.cross_encoder_name,
                    "version": "engine_b_v2",
                },
                "overall_matched_coverage_pct": 0.0,
                "unattributed_plagiarism_pct": 0.0,
                "exact_match_pct": 0.0,
                "patchwriting_pct": 0.0,
                "paraphrase_match_pct": 0.0,
                "properly_quoted_pct": round(self._quoted_ratio(doc), 2),
                "cited_overlap_pct": 0.0,
                "raw_total_overlap_pct": round(self._quoted_ratio(doc), 2),
                "severity_level": "Low",
                "total_body_tokens": sum(s.word_count for s in doc.sentences),
                "total_sentences_analyzed": len(doc.sentences),
                "total_sources_searched": len(local_sources or []) + len(external_sources),
                "exact_matches": [],
                "paraphrase_matches": [],
                "quoted_matches": [],
                "cited_matches": [],
                "section_scores": [],
                "top_sources": [],
                "processing_time_ms": elapsed_ms,
                "limitations": [
                    "No matching external or corpus source segments indexed." if not segments else "Document contains insufficient body sentences."
                ],
            }

        # Encode query sentences & source segments once with Bi-Encoder
        bi = _load_bi_encoder(self.bi_encoder_name)
        ce = _load_cross_encoder(self.cross_encoder_name)

        q_texts = [s.clean_text for s in doc.sentences]
        s_texts = [seg.sentence for seg in segments]
        q_emb = self._encode_sentences_cached(bi, q_texts)
        s_emb = self._encode_sentences_cached(bi, s_texts)
        sim_matrix = np.matmul(q_emb, s_emb.T)  # [Q, S]

        # Track per-sentence disjoint token intervals by exclusivity priority:
        # direct_plagiarism > patchwriting > uncited_paraphrase > properly_quoted > cited_paraphrase
        sent_tokens_list = [_norm_tokens(s.clean_text) for s in doc.sentences]
        total_body_tokens = max(1, sum(len(t) for t in sent_tokens_list))

        exact_matches: List[Dict[str, Any]] = []
        paraphrase_matches: List[Dict[str, Any]] = []
        quoted_matches: List[Dict[str, Any]] = []
        cited_matches: List[Dict[str, Any]] = []

        # Per-sentence intervals & per-source token coverage (to avoid double counting)
        per_sent_cat_intervals: Dict[int, Dict[str, List[Tuple[int, int]]]] = {}
        per_source_sent_intervals: Dict[str, Dict[int, List[Tuple[int, int]]]] = {}
        source_meta: Dict[str, Dict[str, Any]] = {}
        for seg in segments:
            if seg.source_id not in source_meta:
                source_meta[seg.source_id] = {
                    "source_id": seg.source_id,
                    "title": seg.title,
                    "authors": seg.authors,
                    "year": seg.year,
                    "doi": seg.doi,
                    "url": seg.url,
                }

        # Collect semantic pairs needing CrossEncoder verification in one batch
        pending_ce_pairs: List[Tuple[int, int, float]] = []  # (q_idx, s_idx, bi_sim)
        exact_hit_sentences: Set[int] = set()

        for q_idx, srec in enumerate(doc.sentences):
            q_toks = sent_tokens_list[q_idx]
            if len(q_toks) < 6:
                continue
            q_hashes = _winnow_hashes(q_toks, k=5, w=4)

            best_lexical_score = 0.0
            best_lexical_seg_idx = -1
            best_span = (0, 0, 0, 0)

            # Fast pre-filter via either Winnowing hash intersection OR Bi-encoder score
            row_sims = sim_matrix[q_idx]
            top_s_indices = np.argsort(row_sims)[-5:][::-1]

            candidate_s_indices = set(int(i) for i in top_s_indices)
            if q_hashes:
                for s_idx, seg in enumerate(segments):
                    if q_hashes & seg.hashes:
                        candidate_s_indices.add(s_idx)

            for s_idx in candidate_s_indices:
                seg = segments[s_idx]
                max_contig, lcs_len, sp_start, sp_end = _contiguous_and_lcs_span(q_toks, seg.tokens)
                lcs_ratio = lcs_len / max(1, len(q_toks))
                jaccard = (
                    len(q_hashes & seg.hashes) / max(1, len(q_hashes | seg.hashes))
                    if (q_hashes and seg.hashes)
                    else 0.0
                )
                lex_score = max(lcs_ratio, jaccard, max_contig / max(1, len(q_toks)))
                if (max_contig >= 7 or jaccard >= 0.30 or lcs_ratio >= 0.62) and lex_score > best_lexical_score:
                    best_lexical_score = lex_score
                    best_lexical_seg_idx = s_idx
                    best_span = (max_contig, lcs_len, sp_start, sp_end)

            if best_lexical_seg_idx >= 0:
                seg = segments[best_lexical_seg_idx]
                max_contig, lcs_len, sp_start, sp_end = best_span
                exact_hit_sentences.add(q_idx)

                # Determine match span over query sentence tokens
                if max_contig >= 7 and sp_end > sp_start:
                    interval = (sp_start, sp_end)
                else:
                    interval = (0, min(len(q_toks), max(max_contig, lcs_len)))

                if srec.is_quoted:
                    cat = "properly_quoted"
                elif max_contig >= 8 or (lcs_len / len(q_toks)) >= 0.78:
                    cat = "direct_plagiarism"
                else:
                    cat = "patchwriting"

                sim_pct = round(min(100.0, best_lexical_score * 100.0), 1)
                evidence = {
                    "sentence_index": q_idx,
                    "section": srec.section,
                    "sentence": srec.text,
                    "matched_source_sentence": seg.sentence,
                    "source_id": seg.source_id,
                    "source_title": seg.title,
                    "doi": seg.doi,
                    "url": seg.url,
                    "match_type": cat,
                    "similarity": sim_pct,
                    "matched_tokens": interval[1] - interval[0],
                    "total_tokens": len(q_toks),
                    "has_inline_citation": srec.has_inline_citation,
                    "is_quoted": srec.is_quoted,
                }
                per_sent_cat_intervals.setdefault(q_idx, {}).setdefault(cat, []).append(interval)
                per_source_sent_intervals.setdefault(seg.source_id, {}).setdefault(q_idx, []).append(interval)

                if cat == "properly_quoted":
                    quoted_matches.append(evidence)
                else:
                    exact_matches.append(evidence)
            elif not srec.is_boilerplate and not srec.is_quoted:
                # Queue top Bi-Encoder candidates >= retrieval threshold for Cross-Encoder verification
                for s_idx in top_s_indices[:3]:
                    bi_sim = float(row_sims[s_idx])
                    if bi_sim >= self.bi_retrieval_threshold:
                        pending_ce_pairs.append((q_idx, int(s_idx), bi_sim))

        # Batch Bidirectional NLI Cross-Encoder Paraphrase Verification:
        # Requires mutual entailment min(P(entail|q->s), P(entail|s->q)) >= threshold
        # so shared academic vocabulary or contradictory claims are rejected.
        if pending_ce_pairs:
            entail_idx = _find_entailment_idx(ce)
            fwd_texts = [(doc.sentences[qi].clean_text, segments[si].sentence) for qi, si, _ in pending_ce_pairs]
            bwd_texts = [(segments[si].sentence, doc.sentences[qi].clean_text) for qi, si, _ in pending_ce_pairs]

            if "nli" in self.cross_encoder_name.lower():
                raw_fwd = ce.predict(fwd_texts, batch_size=16, apply_softmax=True)
                raw_bwd = ce.predict(bwd_texts, batch_size=16, apply_softmax=True)
                ce_scores = [
                    min(float(rf[entail_idx]), float(rb[entail_idx]))
                    for rf, rb in zip(raw_fwd, raw_bwd)
                ]
            else:
                ce_scores = [float(v) for v in ce.predict(fwd_texts, batch_size=16)]

            best_ce_per_q: Dict[int, Tuple[int, float, float]] = {}
            for (qi, si, bi_sim), ce_val in zip(pending_ce_pairs, ce_scores):
                ce_score = float(ce_val)
                if ce_score >= self.cross_paraphrase_threshold:
                    if qi not in best_ce_per_q or ce_score > best_ce_per_q[qi][1]:
                        best_ce_per_q[qi] = (si, ce_score, bi_sim)

            for qi, (si, ce_score, bi_sim) in best_ce_per_q.items():
                srec = doc.sentences[qi]
                q_toks = sent_tokens_list[qi]
                seg = segments[si]
                cat = "cited_paraphrase" if srec.has_inline_citation else "uncited_paraphrase"
                sim_pct = round(min(100.0, ce_score * 100.0), 1)
                evidence = {
                    "sentence_index": qi,
                    "section": srec.section,
                    "sentence": srec.text,
                    "matched_source_sentence": seg.sentence,
                    "source_id": seg.source_id,
                    "source_title": seg.title,
                    "doi": seg.doi,
                    "url": seg.url,
                    "match_type": cat,
                    "similarity": sim_pct,
                    "bi_encoder_cosine": round(bi_sim, 4),
                    "cross_encoder_score": round(ce_score, 4),
                    "matched_tokens": len(q_toks),
                    "total_tokens": len(q_toks),
                    "has_inline_citation": srec.has_inline_citation,
                    "is_quoted": False,
                }
                interval = (0, len(q_toks))
                per_sent_cat_intervals.setdefault(qi, {}).setdefault(cat, []).append(interval)
                per_source_sent_intervals.setdefault(seg.source_id, {}).setdefault(qi, []).append(interval)

                if cat == "cited_paraphrase":
                    cited_matches.append(evidence)
                else:
                    paraphrase_matches.append(evidence)

        # Also count any quoted sentence without exact local source match under properly_quoted
        for q_idx, srec in enumerate(doc.sentences):
            if srec.is_quoted and "properly_quoted" not in per_sent_cat_intervals.get(q_idx, {}):
                q_toks = sent_tokens_list[q_idx]
                per_sent_cat_intervals.setdefault(q_idx, {}).setdefault("properly_quoted", []).append((0, len(q_toks)))

        # Disjoint hierarchical interval merge per sentence (ZERO DOUBLE COUNTING)
        priority_order = [
            "direct_plagiarism",
            "patchwriting",
            "uncited_paraphrase",
            "properly_quoted",
            "cited_paraphrase",
        ]
        cat_token_counts = {c: 0 for c in priority_order}
        sec_stats: Dict[str, Dict[str, Any]] = {}

        for q_idx, srec in enumerate(doc.sentences):
            n_tok = len(sent_tokens_list[q_idx])
            sec_entry = sec_stats.setdefault(srec.section, {
                "section": srec.section,
                "total_tokens": 0,
                "total_sentences": 0,
                "exact_tokens": 0,
                "paraphrase_tokens": 0,
                "flagged_sentences": 0,
            })
            sec_entry["total_tokens"] += n_tok
            sec_entry["total_sentences"] += 1

            cat_map = per_sent_cat_intervals.get(q_idx, {})
            if not cat_map:
                continue

            # Walk priority order and subtract already-claimed intervals using token boolean mask
            claimed = [False] * n_tok
            sent_exact = 0
            sent_para = 0
            for cat in priority_order:
                for st, en in _merge_intervals(cat_map.get(cat, [])):
                    newly_claimed = 0
                    for ti in range(max(0, st), min(n_tok, en)):
                        if not claimed[ti]:
                            claimed[ti] = True
                            newly_claimed += 1
                    cat_token_counts[cat] += newly_claimed
                    if cat in ("direct_plagiarism", "patchwriting"):
                        sent_exact += newly_claimed
                    elif cat == "uncited_paraphrase":
                        sent_para += newly_claimed

            if sent_exact + sent_para > 0:
                sec_entry["exact_tokens"] += sent_exact
                sec_entry["paraphrase_tokens"] += sent_para
                sec_entry["flagged_sentences"] += 1

        exact_match_pct = round(100.0 * cat_token_counts["direct_plagiarism"] / total_body_tokens, 2)
        patchwriting_pct = round(100.0 * cat_token_counts["patchwriting"] / total_body_tokens, 2)
        paraphrase_pct = round(100.0 * cat_token_counts["uncited_paraphrase"] / total_body_tokens, 2)
        quoted_pct = round(100.0 * cat_token_counts["properly_quoted"] / total_body_tokens, 2)
        cited_pct = round(100.0 * cat_token_counts["cited_paraphrase"] / total_body_tokens, 2)

        unattributed_pct = round(
            min(100.0, exact_match_pct + patchwriting_pct + paraphrase_pct), 2
        )
        raw_total_overlap_pct = round(
            min(100.0, unattributed_pct + quoted_pct + cited_pct), 2
        )

        # Source-wise unique token attribution
        top_sources = []
        for src_id, s_intervals in per_source_sent_intervals.items():
            matched_toks = sum(_covered_token_count(ivs) for ivs in s_intervals.values())
            meta = source_meta[src_id]
            top_sources.append({
                "source_id": src_id,
                "title": meta["title"],
                "authors": meta["authors"],
                "year": meta["year"],
                "doi": meta["doi"],
                "url": meta["url"],
                "similarity": round(min(100.0, 100.0 * matched_toks / total_body_tokens), 2),
                "matched_sentences": len(s_intervals),
                "matched_tokens": matched_toks,
            })
        top_sources.sort(key=lambda x: x["similarity"], reverse=True)

        section_scores = []
        for sec, st in sec_stats.items():
            tt = max(1, st["total_tokens"])
            ex_p = round(100.0 * st["exact_tokens"] / tt, 2)
            pa_p = round(100.0 * st["paraphrase_tokens"] / tt, 2)
            section_scores.append({
                "section": sec,
                "exact_score": ex_p,
                "semantic_score": pa_p,
                "overall_score": round(min(100.0, ex_p + pa_p), 2),
                "flagged_sentences": st["flagged_sentences"],
                "total_sentences": st["total_sentences"],
                "total_tokens": tt,
            })

        severity = (
            "Critical" if unattributed_pct >= 35.0
            else "High" if unattributed_pct >= 20.0
            else "Moderate" if unattributed_pct >= 10.0
            else "Low"
        )

        elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)
        return {
            "model_versions": {
                "bi_encoder": self.bi_encoder_name,
                "cross_encoder": self.cross_encoder_name,
                "version": "engine_b_v2",
            },
            "overall_matched_coverage_pct": unattributed_pct,
            "unattributed_plagiarism_pct": unattributed_pct,
            "exact_match_pct": round(exact_match_pct + patchwriting_pct, 2),
            "verbatim_copy_pct": exact_match_pct,
            "patchwriting_pct": patchwriting_pct,
            "paraphrase_match_pct": paraphrase_pct,
            "properly_quoted_pct": quoted_pct,
            "cited_overlap_pct": cited_pct,
            "raw_total_overlap_pct": raw_total_overlap_pct,
            "severity_level": severity,
            "total_body_tokens": total_body_tokens,
            "total_sentences_analyzed": len(doc.sentences),
            "total_sources_searched": len(source_meta),
            "exact_matches": exact_matches,
            "paraphrase_matches": paraphrase_matches,
            "quoted_matches": quoted_matches,
            "cited_matches": cited_matches,
            "section_scores": section_scores,
            "top_sources": top_sources[:15],
            "processing_time_ms": elapsed_ms,
            "limitations": [
                "External open-access coverage spans OpenAlex, Crossref, Semantic Scholar, and arXiv abstracts; paywalled full-text publisher repositories cannot be directly indexed without institutional access."
            ],
        }

    def _quoted_ratio(self, doc: CleanedDocument) -> float:
        total = max(1, sum(s.word_count for s in doc.sentences))
        q = sum(s.word_count for s in doc.sentences if s.is_quoted)
        return min(100.0, 100.0 * q / total)
