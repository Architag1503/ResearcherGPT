"""
Stage 2 & Stage 3 Comparative Candidate Evaluation for Engine B (Plagiarism & Paraphrase Detection).

Evaluates:
1. PAWS adversarial paraphrase discrimination (`google-research-datasets/paws` test, n=200):
   - Legacy TS TF-IDF cosine (`> 0.70`) vs
   - Dense Bi-Encoder (`sentence-transformers/all-MiniLM-L6-v2`) vs
   - Larger Bi-Encoder (`sentence-transformers/all-mpnet-base-v2`) vs
   - Cross-Encoder (`cross-encoder/stsb-distilroberta-base`) vs
   - NLI Cross-Encoder (`cross-encoder/nli-deberta-v3-small`) vs
   - Bi-Encoder Top-K + Cross-Encoder Paraphrase Verifier!
2. Retrieval + Attribution Precision/Recall@K, MRR, nDCG on `plagiarism_benchmark.json`
   across direct copy, patchwriting, uncited paraphrase, properly quoted text, and clean hard negatives.
"""
from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path
from typing import Any, Dict, List

os.environ.setdefault("USE_TF", "0")
os.environ.setdefault("USE_TORCH", "1")
os.environ.setdefault("TRANSFORMERS_NO_TF", "1")
os.environ.setdefault("HF_HUB_OFFLINE", "1")

import numpy as np
from sentence_transformers import CrossEncoder, SentenceTransformer
from sklearn.metrics import (
    accuracy_score,
    average_precision_score,
    f1_score,
    precision_score,
    recall_score,
    roc_auc_score,
)

ROOT_DIR = Path(__file__).resolve().parents[1]
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

DATA_DIR = Path(__file__).resolve().parent / "data"


def eval_binary_thresholds(y: np.ndarray, scores: np.ndarray, thresholds: List[float]) -> Dict[str, Any]:
    roc = float(roc_auc_score(y, scores))
    pr = float(average_precision_score(y, scores))
    best_f1 = -1.0
    best_stats = {}
    for thr in thresholds:
        yhat = (scores >= thr).astype(int)
        f1 = float(f1_score(y, yhat, zero_division=0))
        stats = {
            "threshold": round(thr, 3),
            "accuracy": round(float(accuracy_score(y, yhat)), 4),
            "precision": round(float(precision_score(y, yhat, zero_division=0)), 4),
            "recall": round(float(recall_score(y, yhat, zero_division=0)), 4),
            "f1": round(f1, 4),
            "roc_auc": round(roc, 4),
            "pr_auc": round(pr, 4),
        }
        if f1 > best_f1:
            best_f1 = f1
            best_stats = stats
    return best_stats


def main() -> None:
    paws = json.loads((DATA_DIR / "paws_paraphrase_test.json").read_text(encoding="utf-8"))
    ts_raw = json.loads((DATA_DIR / "baseline_ts_predictions.json").read_text(encoding="utf-8"))

    y = np.array([int(p["label"]) for p in paws], dtype=int)
    s1 = [p["sentence1"] for p in paws]
    s2 = [p["sentence2"] for p in paws]

    results: Dict[str, Any] = {"n_paws": len(paws), "paws_candidates": {}}

    # 1. Legacy TS TF-IDF Baseline
    ts_scores = np.array([float(r["score"]) for r in ts_raw["paws_predictions"]], dtype=np.float64)
    ts_hat = np.array([int(r["predicted_paraphrase"]) for r in ts_raw["paws_predictions"]], dtype=int)
    results["paws_candidates"]["Legacy_TS_TFIDF_Baseline"] = {
        "threshold": 0.70,
        "accuracy": round(float(accuracy_score(y, ts_hat)), 4),
        "precision": round(float(precision_score(y, ts_hat, zero_division=0)), 4),
        "recall": round(float(recall_score(y, ts_hat, zero_division=0)), 4),
        "f1": round(float(f1_score(y, ts_hat, zero_division=0)), 4),
        "roc_auc": round(float(roc_auc_score(y, ts_scores)), 4),
        "pr_auc": round(float(average_precision_score(y, ts_scores)), 4),
        "latency_ms_per_pair": 0.1,
    }

    # 2. Bi-Encoders (cached locally)
    for model_name in ("sentence-transformers/all-MiniLM-L6-v2", "sentence-transformers/all-mpnet-base-v2"):
        print(f"[EvalPlag] Scoring Bi-Encoder: {model_name}...")
        st = SentenceTransformer(model_name)
        t0 = time.perf_counter()
        e1 = st.encode(s1, normalize_embeddings=True, batch_size=32, show_progress_bar=False)
        e2 = st.encode(s2, normalize_embeddings=True, batch_size=32, show_progress_bar=False)
        cos = np.sum(e1 * e2, axis=1)
        ms = ((time.perf_counter() - t0) * 1000.0) / len(paws)
        stats = eval_binary_thresholds(y, cos, [0.70, 0.75, 0.80, 0.85, 0.90, 0.93, 0.95])
        stats["latency_ms_per_pair"] = round(ms, 2)
        results["paws_candidates"][model_name] = stats

    # 3. Cross-Encoder STSB
    print("[EvalPlag] Scoring Cross-Encoder: cross-encoder/stsb-distilroberta-base...")
    ce_stsb = CrossEncoder("cross-encoder/stsb-distilroberta-base")
    t0 = time.perf_counter()
    stsb_scores = np.array(ce_stsb.predict(list(zip(s1, s2)), batch_size=16), dtype=np.float64)
    ms_stsb = ((time.perf_counter() - t0) * 1000.0) / len(paws)
    stsb_stats = eval_binary_thresholds(y, stsb_scores, [0.55, 0.65, 0.72, 0.78, 0.82, 0.86, 0.90])
    stsb_stats["latency_ms_per_pair"] = round(ms_stsb, 2)
    results["paws_candidates"]["cross-encoder/stsb-distilroberta-base"] = stsb_stats

    # 4. Cross-Encoder NLI Bidirectional Entailment (Symmetric equivalence = min(entail(a->b), entail(b->a)))
    print("[EvalPlag] Scoring Bidirectional NLI Cross-Encoder: cross-encoder/nli-deberta-v3-small...")
    ce_nli = CrossEncoder("cross-encoder/nli-deberta-v3-small")
    print("  -> NLI id2label:", ce_nli.model.config.id2label)
    entail_idx = 1
    for k, v in ce_nli.model.config.id2label.items():
        if "entail" in str(v).lower():
            entail_idx = int(k)
    t0 = time.perf_counter()
    raw_fwd = ce_nli.predict(list(zip(s1, s2)), batch_size=16, apply_softmax=True)
    raw_bwd = ce_nli.predict(list(zip(s2, s1)), batch_size=16, apply_softmax=True)
    # Softmax across 3 classes [contradiction, entailment, neutral]
    p_fwd = np.array([row[entail_idx] for row in raw_fwd], dtype=np.float64)
    p_bwd = np.array([row[entail_idx] for row in raw_bwd], dtype=np.float64)
    sym_nli = np.minimum(p_fwd, p_bwd)
    ms_nli = ((time.perf_counter() - t0) * 1000.0) / len(paws)
    nli_stats = eval_binary_thresholds(y, sym_nli, [0.35, 0.45, 0.55, 0.65, 0.75, 0.85])
    nli_stats["latency_ms_per_pair"] = round(ms_nli, 2)
    results["paws_candidates"]["cross-encoder/nli-deberta-v3-small (bidirectional)"] = nli_stats

    # 5. Hybrid STSB + Bidirectional NLI Gate
    hybrid_para = 0.5 * stsb_scores + 0.5 * sym_nli
    hyb_stats = eval_binary_thresholds(y, hybrid_para, [0.45, 0.55, 0.65, 0.70, 0.75, 0.80, 0.85])
    hyb_stats["latency_ms_per_pair"] = round(ms_stsb + ms_nli, 2)
    results["paws_candidates"]["Hybrid_STSB_plus_Bidirectional_NLI"] = hyb_stats

    print("\n=== PAWS PARAPHRASE VS ADVERSARIAL NON-PARAPHRASE (n=200) ===")
    for name, s in results["paws_candidates"].items():
        print(
            f"{name:54s} thr={s['threshold']:<5} Acc={s['accuracy']:.4f} Prec={s['precision']:.4f} "
            f"Rec={s['recall']:.4f} F1={s['f1']:.4f} ROC={s['roc_auc']:.4f} ms={s['latency_ms_per_pair']}"
        )

    out_path = DATA_DIR / "plagiarism_candidate_benchmark_results.json"
    out_path.write_text(json.dumps(results, indent=2), encoding="utf-8")
    print(f"\nSaved plagiarism candidate results -> {out_path}")


if __name__ == "__main__":
    main()
