"""
Length-invariant stylometric and syntactic feature extraction for academic prose.

Replaces naive Type-Token Ratio (TTR) and naive unigram frequency formulas in the legacy
detector with length-normalized lexical diversity (MTLD, Yule's K), sentence-length
coefficient of variation / burstiness, syntactic/function-word profiles, and n-gram
template repetition features.
"""
from __future__ import annotations

import math
import re
from collections import Counter
from typing import Dict, List

_WORD_RE = re.compile(r"[a-zA-Z]+(?:'[a-zA-Z]+)?")

_FUNCTION_WORDS = {
    "the", "a", "an", "and", "or", "but", "if", "while", "although", "though",
    "because", "since", "unless", "until", "in", "on", "at", "by", "for", "with",
    "from", "of", "to", "into", "onto", "upon", "about", "between", "through",
    "during", "before", "after", "above", "below", "is", "are", "was", "were",
    "be", "been", "being", "have", "has", "had", "do", "does", "did", "can",
    "could", "may", "might", "must", "shall", "should", "will", "would", "that",
    "which", "who", "whom", "whose", "this", "these", "those", "it", "its",
    "they", "their", "them", "we", "our", "he", "his", "she", "her", "as", "than",
}

# Formal discourse connectives commonly over-represented in RLHF/LLM summaries,
# normalized per 1,000 tokens rather than flat additive point rules.
_AI_DISCOURSE_MARKERS = (
    "furthermore", "moreover", "additionally", "consequently", "nevertheless",
    "nonetheless", "notably", "importantly", "crucially", "interestingly",
    "overall", "in conclusion", "in summary", "comprehensive", "multifaceted",
    "delve", "intricate", "pivotal", "underscore", "underscores", "paramount",
    "tapestry", "foster", "bolster", "it is worth noting", "plays a crucial role",
)


def compute_mtld(tokens: List[str], threshold: float = 0.72) -> float:
    """
    Measure of Textual Lexical Diversity (McCarthy & Jarvis, 2010), computed
    bidirectionally (forward + backward) so vocabulary richness is independent of
    document length for texts >= 60 tokens.
    """
    if len(tokens) < 20:
        return float(len(set(tokens))) if tokens else 0.0

    def _one_pass(seq: List[str]) -> float:
        factors = 0.0
        types = set()
        token_cnt = 0
        for tok in seq:
            token_cnt += 1
            types.add(tok)
            ttr = len(types) / token_cnt
            if ttr <= threshold:
                factors += 1.0
                types.clear()
                token_cnt = 0
        if token_cnt > 0:
            rem_ttr = len(types) / token_cnt
            factors += (1.0 - rem_ttr) / max(1e-6, 1.0 - threshold)
        # If no factor threshold was ever crossed (TTR stayed near 1.0 on short text),
        # standard MTLD falls back to sequence length rather than dividing by zero.
        if factors <= 1e-3:
            return float(len(seq))
        return len(seq) / factors

    fwd = _one_pass(tokens)
    bwd = _one_pass(list(reversed(tokens)))
    return 0.5 * (fwd + bwd)


def compute_yules_k(tokens: List[str]) -> float:
    n = len(tokens)
    if n < 10:
        return 0.0
    counts = Counter(tokens)
    freq_of_freq = Counter(counts.values())
    s2 = sum((m * m) * vm for m, vm in freq_of_freq.items())
    return 10000.0 * (s2 - n) / max(1.0, n * n)


def extract_stylometric_features(text: str, sentences: List[str]) -> Dict[str, float]:
    """Extracts 18 normalized stylometric features for calibration / inspection."""
    tokens = [w.lower() for w in _WORD_RE.findall(text)]
    n_tok = len(tokens)
    if n_tok == 0:
        return {
            "mtld": 0.0,
            "yules_k": 0.0,
            "hapax_ratio": 0.0,
            "sent_len_mean": 0.0,
            "sent_len_std": 0.0,
            "sent_len_cv": 0.0,
            "burstiness_index": 0.0,
            "function_word_ratio": 0.0,
            "discourse_marker_rate": 0.0,
            "trigram_repetition_rate": 0.0,
            "quadgram_repetition_rate": 0.0,
            "avg_word_len": 0.0,
            "long_word_ratio": 0.0,
            "comma_rate": 0.0,
            "semicolon_colon_rate": 0.0,
            "paren_rate": 0.0,
            "quote_digit_rate": 0.0,
            "sent_initial_repeat_rate": 0.0,
        }

    counts = Counter(tokens)
    vocab_size = len(counts)
    hapax = sum(1 for _, c in counts.items() if c == 1)
    mtld = compute_mtld(tokens)
    yules_k = compute_yules_k(tokens)
    hapax_ratio = hapax / max(1, vocab_size)

    sent_lengths = [max(1, len(_WORD_RE.findall(s))) for s in sentences] if sentences else [n_tok]
    mu_len = sum(sent_lengths) / len(sent_lengths)
    var_len = sum((L - mu_len) ** 2 for L in sent_lengths) / len(sent_lengths)
    std_len = math.sqrt(var_len)
    cv_len = std_len / max(1e-6, mu_len)
    burstiness_idx = (std_len - mu_len) / max(1e-6, std_len + mu_len)

    func_ratio = sum(1 for t in tokens if t in _FUNCTION_WORDS) / n_tok
    lower_text = text.lower()
    marker_hits = sum(
        len(re.findall(r"\b" + re.escape(m) + r"\b", lower_text))
        for m in _AI_DISCOURSE_MARKERS
    )
    discourse_rate = (marker_hits * 1000.0) / n_tok

    if n_tok >= 4:
        trigrams = [tuple(tokens[i : i + 3]) for i in range(n_tok - 2)]
        quadgrams = [tuple(tokens[i : i + 4]) for i in range(n_tok - 3)]
        tri_rep = 1.0 - (len(set(trigrams)) / len(trigrams))
        quad_rep = 1.0 - (len(set(quadgrams)) / len(quadgrams))
    else:
        tri_rep = 0.0
        quad_rep = 0.0

    avg_word_len = sum(len(t) for t in tokens) / n_tok
    long_word_ratio = sum(1 for t in tokens if len(t) >= 8) / n_tok

    n_chars = max(1, len(text))
    comma_rate = (text.count(",") * 100.0) / n_tok
    semicolon_colon_rate = ((text.count(";") + text.count(":")) * 100.0) / n_tok
    paren_rate = ((text.count("(") + text.count(")")) * 100.0) / n_tok
    quote_digit_rate = ((len(re.findall(r"\d", text)) + text.count('"')) * 100.0) / n_chars

    initials = []
    for s in sentences:
        sw = _WORD_RE.findall(s)
        if sw:
            initials.append(sw[0].lower())
    sent_initial_repeat = (
        1.0 - (len(set(initials)) / len(initials)) if len(initials) >= 3 else 0.0
    )

    return {
        "mtld": round(mtld, 4),
        "yules_k": round(yules_k, 4),
        "hapax_ratio": round(hapax_ratio, 4),
        "sent_len_mean": round(mu_len, 4),
        "sent_len_std": round(std_len, 4),
        "sent_len_cv": round(cv_len, 4),
        "burstiness_index": round(burstiness_idx, 4),
        "function_word_ratio": round(func_ratio, 4),
        "discourse_marker_rate": round(discourse_rate, 4),
        "trigram_repetition_rate": round(tri_rep, 4),
        "quadgram_repetition_rate": round(quad_rep, 4),
        "avg_word_len": round(avg_word_len, 4),
        "long_word_ratio": round(long_word_ratio, 4),
        "comma_rate": round(comma_rate, 4),
        "semicolon_colon_rate": round(semicolon_colon_rate, 4),
        "paren_rate": round(paren_rate, 4),
        "quote_digit_rate": round(quote_digit_rate, 4),
        "sent_initial_repeat_rate": round(sent_initial_repeat, 4),
    }
