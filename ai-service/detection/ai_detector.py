"""
Engine A: Calibrated Hybrid AI-Generated Content Detector.

Combines three orthogonal forensic families selected via Stage 3 ablation:
1. Calibrated Neural Encoders (logits from benchmarked RoBERTa AI detectors)
2. Causal LM Statistical Forensics (`distilgpt2`: Analytical Fast-DetectGPT conditional
   probability curvature, GLTR rank distribution, token entropy, true perplexity)
3. Length-Invariant Stylometry (MTLD, Yule's K, hapax ratio, sentence-length CV & burstiness,
   function-word & discourse-marker rates)

Produces distinct, non-conflated quantities:
- `ai_likelihood_probability` (calibrated document probability)
- `ai_text_coverage_pct` (token-weighted proportion of prose classified as AI-like)
- `uncertainty` & 95% confidence bounds (derived from token count, cross-model disagreement, and margin)
- `abstention` state for short (< 120 words) or unsupported non-English inputs
- Granular authorship category (Human, AI-Polished Human, Mixed Human/AI, Human-Edited AI, Predominantly AI)
"""
from __future__ import annotations

import json
import logging
import math
import time
from functools import lru_cache
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
import torch
from transformers import AutoModelForSequenceClassification, AutoTokenizer

from .lm_statistical import LMStatisticalAnalyzer
from .preprocessing import CleanedDocument, preprocess_academic_document
from .stylometry import extract_stylometric_features

logger = logging.getLogger(__name__)

DEFAULT_CAL_PATH = Path(__file__).resolve().parent / "models" / "ai_calibration_v1.json"


def _find_ai_label_index(id2label: Dict[Any, str]) -> int:
    normalized = {int(k): str(v).lower() for k, v in id2label.items()}
    for idx, lbl in normalized.items():
        if any(k in lbl for k in ("chatgpt", "fake", "ai", "generated", "machine", "bot")):
            if "human" not in lbl and "real" not in lbl:
                return idx
    return 1 if 1 in normalized else 0


@lru_cache(maxsize=4)
def _load_seq_classifier(model_name: str) -> Tuple[AutoTokenizer, AutoModelForSequenceClassification, int]:
    try:
        tok = AutoTokenizer.from_pretrained(model_name, local_files_only=True)
        mod = AutoModelForSequenceClassification.from_pretrained(model_name, local_files_only=True)
    except Exception:
        tok = AutoTokenizer.from_pretrained(model_name, local_files_only=False)
        mod = AutoModelForSequenceClassification.from_pretrained(model_name, local_files_only=False)
    mod.eval()
    ai_idx = _find_ai_label_index(mod.config.id2label)
    return tok, mod, ai_idx


def _logit(p: float) -> float:
    c = min(1.0 - 1e-4, max(1e-4, p))
    return math.log(c / (1.0 - c))


def _sigmoid(z: float) -> float:
    if z >= 0:
        return 1.0 / (1.0 + math.exp(-min(40.0, z)))
    ez = math.exp(max(-40.0, z))
    return ez / (1.0 + ez)


class AIContentDetector:
    """Calibrated Multi-Signal AI Authorship Analyzer (Engine A)."""

    MIN_WORDS_FOR_DETECTION = 120

    def __init__(self, calibration_path: Optional[Path] = None):
        self.calibration_path = Path(calibration_path or DEFAULT_CAL_PATH)
        self.calibration = self._load_calibration()
        lm_name = self.calibration.get("lm_model", "distilgpt2") if self.calibration else "distilgpt2"
        self.lm_analyzer = LMStatisticalAnalyzer(model_name=lm_name)

    def _load_calibration(self) -> Optional[Dict[str, Any]]:
        if self.calibration_path.exists():
            try:
                return json.loads(self.calibration_path.read_text(encoding="utf-8"))
            except Exception as exc:
                logger.warning("Failed to load calibration artifact %s: %s", self.calibration_path, exc)
        return None

    def reload_calibration(self) -> None:
        self.calibration = self._load_calibration()

    def _score_neural_chunks(self, model_name: str, chunks: List[str]) -> List[float]:
        if not chunks:
            return []
        tok, mod, ai_idx = _load_seq_classifier(model_name)
        scores: List[float] = []
        with torch.no_grad():
            for i in range(0, len(chunks), 8):
                batch = chunks[i : i + 8]
                enc = tok(batch, padding=True, truncation=True, max_length=512, return_tensors="pt")
                logits = mod(**enc).logits
                probs = torch.softmax(logits, dim=-1)[:, ai_idx].cpu().tolist()
                scores.extend(float(p) for p in probs)
        return scores

    def _build_passage_windows(self, doc: CleanedDocument) -> List[Dict[str, Any]]:
        """Groups short paragraphs into 80-350 word passage windows for stable passage scoring."""
        windows: List[Dict[str, Any]] = []
        buf_texts: List[str] = []
        buf_words = 0
        buf_sec = doc.paragraphs[0]["section"] if doc.paragraphs else "Body"

        for para in doc.paragraphs:
            txt = para["text"]
            wc = para["word_count"]
            if wc == 0:
                continue
            if buf_words > 0 and (buf_words + wc > 320 or para["section"] != buf_sec):
                windows.append({"section": buf_sec, "text": " ".join(buf_texts), "word_count": buf_words})
                buf_texts = []
                buf_words = 0
            buf_sec = para["section"]
            buf_texts.append(txt)
            buf_words += wc

        if buf_texts:
            windows.append({"section": buf_sec, "text": " ".join(buf_texts), "word_count": buf_words})

        if not windows and doc.clean_prose_text:
            windows.append({"section": "Body", "text": doc.clean_prose_text, "word_count": doc.word_count})
        return windows

    def _calibrate_vector(self, feat_map: Dict[str, float]) -> float:
        cal = self.calibration
        if not cal:
            # Conservative fallback only when calibration JSON has not been generated yet
            p_hs = _sigmoid(feat_map.get("logit_chatgpt_detector", 0.0))
            p_fk = _sigmoid(feat_map.get("logit_fakespot", 0.0))
            return 0.5 * p_hs + 0.5 * p_fk

        names = cal["feature_names"]
        means = cal["scaler_mean"]
        scales = cal["scaler_scale"]
        weights = cal["weights"]
        z = float(cal["intercept"])
        for nm, mu, sc, w in zip(names, means, scales, weights):
            x = float(feat_map.get(nm, 0.0))
            x_std = (x - mu) / (sc if abs(sc) > 1e-8 else 1.0)
            z += w * x_std
        return _sigmoid(z)

    def analyze(
        self,
        title: str = "",
        sections: Optional[List[dict]] = None,
        references: Optional[List[str]] = None,
        full_text: Optional[str] = None,
    ) -> Dict[str, Any]:
        t0 = time.perf_counter()
        doc = preprocess_academic_document(
            title=title,
            sections=sections,
            references=references,
            full_text=full_text,
        )

        # Fairness & Validity Abstention Gate (check non-English script before word count so CJK unspaced scripts report accurately)
        if not doc.is_english_likely or doc.word_count < self.MIN_WORDS_FOR_DETECTION:
            reason = (
                f"Unsupported or non-English dominant script detected (non-ASCII ratio={doc.non_ascii_ratio:.2f}); English calibration models abstain to prevent unfair false accusations."
                if not doc.is_english_likely
                else f"Document prose has only {doc.word_count} tokens (< {self.MIN_WORDS_FOR_DETECTION} minimum required for reliable statistical & neural estimation)."
            )
            return {
                "abstained": True,
                "abstention_reason": reason,
                "classification": "Insufficient Evidence (Abstained)",
                "ai_likelihood_probability": 0.0,
                "human_likelihood_probability": 0.0,
                "ai_text_coverage_pct": 0.0,
                "confidence": "Insufficient Evidence",
                "uncertainty": 1.0,
                "confidence_interval_95": [0.0, 1.0],
                "model_disagreement": 0.0,
                "linguistic_signals": {
                    "word_count": doc.word_count,
                    "perplexity": 0.0,
                    "fast_detect_curvature": 0.0,
                    "gltr_top10": 0.0,
                    "mtld": 0.0,
                    "burstiness": 0.0,
                },
                "passage_analysis": [],
                "sentence_analysis": [],
                "highlighted_passages": [],
                "model_versions": {
                    "calibration_version": (self.calibration or {}).get("version", "uncalibrated"),
                    "neural_models": (self.calibration or {}).get("neural_models", []),
                    "lm_model": self.lm_analyzer.model_name,
                },
                "processing_time_ms": round((time.perf_counter() - t0) * 1000.0, 2),
                "limitations": [
                    reason,
                    "AI detection reflects statistical similarity to LLM distributions and never proves author misconduct.",
                ],
            }

        windows = self._build_passage_windows(doc)
        win_texts = [w["text"] for w in windows]
        neural_names = (self.calibration or {}).get(
            "neural_models",
            ["Hello-SimpleAI/chatgpt-detector-roberta", "fakespot-ai/roberta-base-ai-text-detection-v1"],
        )

        # Score passages on both benchmarked neural encoders
        neural_win_scores: Dict[str, List[float]] = {}
        for m_name in neural_names:
            neural_win_scores[m_name] = self._score_neural_chunks(m_name, win_texts)

        # Extract document-level & passage-level statistical LM + stylometric signals
        sent_strings = [s.clean_text for s in doc.sentences]
        doc_stylo = extract_stylometric_features(doc.clean_prose_text, sent_strings)
        doc_lm = self.lm_analyzer.analyze(doc.clean_prose_text)

        # Token-weighted average log-odds per neural model across passages
        total_w = max(1, sum(w["word_count"] for w in windows))
        doc_neural_probs: Dict[str, float] = {}
        for m_name, sc_list in neural_win_scores.items():
            weighted_p = sum(w["word_count"] * p for w, p in zip(windows, sc_list)) / total_w
            doc_neural_probs[m_name] = weighted_p

        hs_p = doc_neural_probs.get(neural_names[0], 0.5)
        fk_p = doc_neural_probs.get(neural_names[1], hs_p) if len(neural_names) > 1 else hs_p

        doc_feat_map = {
            "logit_chatgpt_detector": _logit(hs_p),
            "logit_fakespot": _logit(fk_p),
            **doc_lm,
            **doc_stylo,
        }
        doc_ai_prob = self._calibrate_vector(doc_feat_map)

        # Passage-level calibrated scoring & token-weighted AI text coverage
        passage_analysis: List[Dict[str, Any]] = []
        sentence_analysis: List[Dict[str, Any]] = []
        ai_tokens_covered = 0
        soft_ai_tokens = 0.0
        passage_probs: List[float] = []

        for idx, win in enumerate(windows):
            w_p_hs = neural_win_scores[neural_names[0]][idx]
            w_p_fk = neural_win_scores[neural_names[1]][idx] if len(neural_names) > 1 else w_p_hs
            if win["word_count"] >= 45:
                w_lm = self.lm_analyzer.analyze(win["text"])
                w_sents = [s.clean_text for s in doc.sentences if s.text in win["text"]] or [win["text"]]
                w_stylo = extract_stylometric_features(win["text"], w_sents)
                w_feat = {"logit_chatgpt_detector": _logit(w_p_hs), "logit_fakespot": _logit(w_p_fk), **w_lm, **w_stylo}
                p_cal = self._calibrate_vector(w_feat)
            else:
                p_cal = 0.5 * w_p_hs + 0.5 * w_p_fk

            passage_probs.append(p_cal)
            soft_ai_tokens += win["word_count"] * p_cal
            is_ai_passage = p_cal >= 0.55
            if is_ai_passage:
                ai_tokens_covered += win["word_count"]

            label = (
                "High AI-Likelihood" if p_cal >= 0.72
                else "Moderate / Mixed Signals" if p_cal >= 0.45
                else "Human-Likely"
            )
            passage_analysis.append({
                "passage_index": idx,
                "section": win["section"],
                "word_count": win["word_count"],
                "ai_probability": round(p_cal * 100.0, 2),
                "neural_chatgpt_detector": round(w_p_hs * 100.0, 2),
                "neural_fakespot": round(w_p_fk * 100.0, 2),
                "label": label,
                "text_preview": win["text"][:260] + ("..." if len(win["text"]) > 260 else ""),
            })

        # Sentence-level screening using the best single fast sentence model (`fakespot` / `hs`) + window context
        if doc.sentences:
            sent_texts_eval = [s.clean_text for s in doc.sentences[:80]]
            sent_scores_m1 = self._score_neural_chunks(neural_names[0], sent_texts_eval)
            sent_scores_m2 = (
                self._score_neural_chunks(neural_names[1], sent_texts_eval)
                if len(neural_names) > 1
                else sent_scores_m1
            )
            for srec, s1, s2 in zip(doc.sentences[:80], sent_scores_m1, sent_scores_m2):
                # Shrink short single-sentence estimates slightly toward document calibration to avoid wild variance on short sentences
                raw_s = 0.5 * s1 + 0.5 * s2
                shrink = min(1.0, srec.word_count / 28.0)
                blended = shrink * raw_s + (1.0 - shrink) * doc_ai_prob
                sentence_analysis.append({
                    "sentence_index": srec.index,
                    "section": srec.section,
                    "word_count": srec.word_count,
                    "sentence": srec.text,
                    "ai_probability": round(blended * 100.0, 2),
                    "is_flagged": blended >= 0.65 and srec.word_count >= 10,
                })

        ai_coverage_pct = round(100.0 * ai_tokens_covered / total_w, 2)
        expected_coverage_pct = round(100.0 * soft_ai_tokens / total_w, 2)

        # Uncertainty estimation: combines token sufficiency + inter-model disagreement + boundary proximity
        lm_only_signal = _sigmoid(0.65 * doc_lm["fast_detect_curvature"] + 3.0 * (doc_lm["gltr_top10"] - 0.55))
        disagreement = float(np.std([hs_p, fk_p, lm_only_signal]))
        length_uncertainty = max(0.0, min(0.35, 65.0 / max(120, doc.word_count) - 0.10))
        boundary_uncertainty = max(0.0, 0.25 * (1.0 - 2.0 * abs(doc_ai_prob - 0.5)))
        uncertainty = min(0.95, round(0.45 * disagreement + 0.35 * length_uncertainty + 0.20 * boundary_uncertainty, 4))

        half_width = min(0.45, 0.08 + 0.55 * uncertainty)
        ci_low = round(max(0.0, doc_ai_prob - half_width) * 100.0, 1)
        ci_high = round(min(1.0, doc_ai_prob + half_width) * 100.0, 1)

        conf_label = (
            "High" if uncertainty < 0.18 and doc.word_count >= 250
            else "Medium" if uncertainty < 0.32
            else "Low"
        )

        # Mixed authorship detection via bimodal passage gap
        has_bimodal_mix = (
            len(passage_probs) >= 2
            and min(passage_probs) < 0.32
            and max(passage_probs) >= 0.70
        )

        if doc_ai_prob < 0.28 and ai_coverage_pct < 15.0:
            classification = "Predominantly Human-Written"
        elif has_bimodal_mix and 15.0 <= ai_coverage_pct < 80.0:
            classification = "Mixed Human & AI-Generated Content"
        elif doc_ai_prob < 0.48:
            classification = "Human-Written (Light Editing / Formal Ambiguity)"
        elif doc_ai_prob < 0.72 or disagreement >= 0.22:
            classification = "AI-Generated (Human-Edited / Paraphrased Signals)"
        else:
            classification = "Predominantly AI-Generated"

        highlighted = [p for p in passage_analysis if p["ai_probability"] >= 55.0]
        elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)

        return {
            "abstained": False,
            "abstention_reason": None,
            "classification": classification,
            "ai_likelihood_probability": round(doc_ai_prob * 100.0, 2),
            "human_likelihood_probability": round((1.0 - doc_ai_prob) * 100.0, 2),
            "ai_text_coverage_pct": ai_coverage_pct,
            "expected_ai_coverage_pct": expected_coverage_pct,
            "confidence": conf_label,
            "uncertainty": uncertainty,
            "confidence_interval_95": [ci_low, ci_high],
            "model_disagreement": round(disagreement, 4),
            "signal_breakdown": {
                "neural_chatgpt_detector_pct": round(hs_p * 100.0, 2),
                "neural_fakespot_pct": round(fk_p * 100.0, 2),
                "lm_statistical_signal_pct": round(lm_only_signal * 100.0, 2),
            },
            "linguistic_signals": {
                "word_count": doc.word_count,
                "perplexity": doc_lm["lm_perplexity"],
                "mean_token_entropy": doc_lm["mean_token_entropy"],
                "fast_detect_curvature": doc_lm["fast_detect_curvature"],
                "gltr_top10": doc_lm["gltr_top10"],
                "gltr_top100": doc_lm["gltr_top100"],
                "mtld": doc_stylo["mtld"],
                "yules_k": doc_stylo["yules_k"],
                "burstiness": doc_stylo["sent_len_cv"],
                "discourse_marker_rate": doc_stylo["discourse_marker_rate"],
            },
            "passage_analysis": passage_analysis,
            "sentence_analysis": sentence_analysis,
            "highlighted_passages": highlighted,
            "model_versions": {
                "calibration_version": (self.calibration or {}).get("version", "uncalibrated_fallback"),
                "neural_models": neural_names,
                "lm_model": self.lm_analyzer.model_name,
            },
            "processing_time_ms": elapsed_ms,
            "limitations": [
                "Probabilistic estimate only; formal academic prose and non-native English writing may show elevated stylistic regularity.",
                "Heavy human post-editing or paraphrasing lowers individual detector certainty and increases inter-model disagreement.",
                "Sentence-level scores are noisier than full-document calibrated estimates and are intended for passage review, not accusation.",
            ],
        }
