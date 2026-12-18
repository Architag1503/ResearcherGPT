"""
Stage 2 & Stage 3 Comparative Candidate Evaluation + GroupKFold Ablation Study
for Engine A (AI-Generated Content Detection).

Strictly prevents data leakage by grouping via `group_id` (paired prompts/titles stay
together in every fold). Never fabricates metrics; writes full observed JSON report.
"""
from __future__ import annotations

import json
import os
import sys
import time
from collections import defaultdict
from pathlib import Path
from typing import Any, Dict, List, Tuple

os.environ.setdefault("USE_TF", "0")
os.environ.setdefault("USE_TORCH", "1")
os.environ.setdefault("TRANSFORMERS_NO_TF", "1")
os.environ.setdefault("HF_HUB_OFFLINE", "1")

import numpy as np
import torch
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import (
    accuracy_score,
    average_precision_score,
    brier_score_loss,
    confusion_matrix,
    f1_score,
    precision_score,
    recall_score,
    roc_auc_score,
)
from sklearn.model_selection import GroupKFold
from sklearn.preprocessing import StandardScaler
from transformers import AutoModelForSequenceClassification, AutoTokenizer

ROOT_DIR = Path(__file__).resolve().parents[1]
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from detection.lm_statistical import LMStatisticalAnalyzer
from detection.preprocessing import preprocess_academic_document
from detection.stylometry import extract_stylometric_features

DATA_DIR = Path(__file__).resolve().parent / "data"

NEURAL_CANDIDATES = [
    "Hello-SimpleAI/chatgpt-detector-roberta",
    "fakespot-ai/roberta-base-ai-text-detection-v1",
    "openai-community/roberta-base-openai-detector",
]


def compute_ece(y_true: np.ndarray, y_prob: np.ndarray, n_bins: int = 10) -> Tuple[float, List[Dict[str, float]]]:
    bins = np.linspace(0.0, 1.0, n_bins + 1)
    ece = 0.0
    bin_stats = []
    n = max(1, len(y_true))
    for i in range(n_bins):
        lo, hi = bins[i], bins[i + 1]
        if i == n_bins - 1:
            mask = (y_prob >= lo) & (y_prob <= hi)
        else:
            mask = (y_prob >= lo) & (y_prob < hi)
        cnt = int(mask.sum())
        if cnt == 0:
            bin_stats.append({"bin_low": round(float(lo), 2), "bin_high": round(float(hi), 2), "count": 0, "conf": 0.0, "acc": 0.0})
            continue
        conf = float(y_prob[mask].mean())
        acc = float(y_true[mask].mean())
        ece += (cnt / n) * abs(acc - conf)
        bin_stats.append({
            "bin_low": round(float(lo), 2),
            "bin_high": round(float(hi), 2),
            "count": cnt,
            "conf": round(conf, 4),
            "acc": round(acc, 4),
        })
    return round(float(ece), 4), bin_stats


def summarize_metrics(y_true: np.ndarray, y_prob: np.ndarray, threshold: float = 0.5) -> Dict[str, Any]:
    y_hat = (y_prob >= threshold).astype(int)
    tn, fp, fn, tp = confusion_matrix(y_true, y_hat, labels=[0, 1]).ravel()
    fpr = float(fp / max(1, fp + tn))
    fnr = float(fn / max(1, fn + tp))
    ece, cal_bins = compute_ece(y_true, y_prob)
    roc = float(roc_auc_score(y_true, y_prob)) if len(np.unique(y_true)) > 1 else 0.0
    pr = float(average_precision_score(y_true, y_prob)) if len(np.unique(y_true)) > 1 else 0.0
    return {
        "threshold": threshold,
        "accuracy": round(float(accuracy_score(y_true, y_hat)), 4),
        "precision": round(float(precision_score(y_true, y_hat, zero_division=0)), 4),
        "recall": round(float(recall_score(y_true, y_hat, zero_division=0)), 4),
        "f1": round(float(f1_score(y_true, y_hat, zero_division=0)), 4),
        "roc_auc": round(roc, 4),
        "pr_auc": round(pr, 4),
        "fpr": round(fpr, 4),
        "fnr": round(fnr, 4),
        "brier": round(float(brier_score_loss(y_true, y_prob)), 4),
        "ece": ece,
        "confusion_matrix": {"tn": int(tn), "fp": int(fp), "fn": int(fn), "tp": int(tp)},
        "calibration_bins": cal_bins,
    }


def _find_ai_label_index(id2label: Dict[Any, str], model_name: str) -> int:
    """Identifies which logit index corresponds to AI/ChatGPT/Fake across different HF models."""
    normalized = {int(k): str(v).lower() for k, v in id2label.items()}
    for idx, lbl in normalized.items():
        if any(k in lbl for k in ("chatgpt", "fake", "ai", "generated", "machine", "bot")):
            if "human" not in lbl and "real" not in lbl:
                return idx
    # Fallback inspection based on model conventions
    if "openai-detector" in model_name:
        # openai-community/roberta-base-openai-detector: Fake=0, Real=1
        for idx, lbl in normalized.items():
            if "fake" in lbl or "0" in lbl:
                return idx
    return 1 if 1 in normalized else 0


def score_neural_candidate(model_name: str, texts: List[str], batch_size: int = 16) -> Tuple[np.ndarray, float]:
    print(f"[EvalAI] Scoring neural candidate: {model_name} ...", flush=True)
    tokenizer = AutoTokenizer.from_pretrained(model_name, local_files_only=True)
    model = AutoModelForSequenceClassification.from_pretrained(model_name, local_files_only=True)
    model.eval()
    ai_idx = _find_ai_label_index(model.config.id2label, model_name)
    print(f"  -> id2label={model.config.id2label}, using AI index={ai_idx}", flush=True)

    # Sort indices by approximate character length so padding inside batches stays minimal
    order = sorted(range(len(texts)), key=lambda idx: len(texts[idx]))
    probs = np.zeros(len(texts), dtype=np.float64)
    t0 = time.perf_counter()
    with torch.no_grad():
        for start in range(0, len(order), batch_size):
            batch_indices = order[start : start + batch_size]
            batch = [texts[idx] for idx in batch_indices]
            enc = tokenizer(
                batch,
                padding=True,
                truncation=True,
                max_length=512,
                return_tensors="pt",
            )
            logits = model(**enc).logits
            sm = torch.softmax(logits, dim=-1)[:, ai_idx].cpu().numpy()
            for bi, p_val in zip(batch_indices, sm):
                probs[bi] = float(p_val)
            if (start // batch_size) % 20 == 0:
                print(f"    batch {start // batch_size + 1}/{(len(order) + batch_size - 1) // batch_size}", flush=True)
    ms_per_doc = ((time.perf_counter() - t0) * 1000.0) / max(1, len(texts))
    print(f"  -> Finished {model_name} ({ms_per_doc:.2f} ms/doc)", flush=True)
    return probs, round(ms_per_doc, 2)


def group_kfold_oof(
    X: np.ndarray,
    y: np.ndarray,
    groups: np.ndarray,
    c_val: float = 0.5,
) -> Tuple[np.ndarray, Dict[str, Any]]:
    gkf = GroupKFold(n_splits=5)
    oof_probs = np.zeros(len(y), dtype=np.float64)
    for train_idx, val_idx in gkf.split(X, y, groups):
        scaler = StandardScaler()
        X_tr = scaler.fit_transform(X[train_idx])
        X_va = scaler.transform(X[val_idx])
        clf = LogisticRegression(C=c_val, max_iter=1000, random_state=42)
        clf.fit(X_tr, y[train_idx])
        oof_probs[val_idx] = clf.predict_proba(X_va)[:, 1]

    # Fit final production scaler + logistic weights across full benchmark (used ONLY after OOF eval)
    final_scaler = StandardScaler()
    X_scaled = final_scaler.fit_transform(X)
    final_clf = LogisticRegression(C=c_val, max_iter=1000, random_state=42)
    final_clf.fit(X_scaled, y)
    artifacts = {
        "mean": [round(float(v), 6) for v in final_scaler.mean_],
        "scale": [round(float(v), 6) for v in final_scaler.scale_],
        "coef": [round(float(v), 6) for v in final_clf.coef_[0]],
        "intercept": round(float(final_clf.intercept_[0]), 6),
    }
    return oof_probs, artifacts


def main() -> None:
    bench_path = DATA_DIR / "ai_detection_benchmark.json"
    docs = json.loads(bench_path.read_text(encoding="utf-8"))
    print(f"[EvalAI] Loaded {len(docs)} documents from {bench_path.name}")

    y = np.array([int(d["label"]) for d in docs], dtype=int)
    groups = np.array([str(d["group_id"]) for d in docs])
    datasets = np.array([str(d["dataset"]) for d in docs])
    generators = np.array([str(d["generator"]) for d in docs])
    attacks = np.array([str(d["attack"]) for d in docs])

    # Preprocess all docs cleanly
    cleaned_texts: List[str] = []
    stylo_rows: List[Dict[str, float]] = []
    t_stylo0 = time.perf_counter()
    for d in docs:
        cdoc = preprocess_academic_document(title=d.get("title", ""), full_text=d["text"])
        cleaned_texts.append(cdoc.clean_prose_text or d["text"])
        sent_texts = [s.clean_text for s in cdoc.sentences] or [d["text"]]
        stylo_rows.append(extract_stylometric_features(cleaned_texts[-1], sent_texts))
    stylo_ms = ((time.perf_counter() - t_stylo0) * 1000.0) / max(1, len(docs))

    stylo_keys = [
        "mtld", "yules_k", "hapax_ratio", "sent_len_mean", "sent_len_cv",
        "burstiness_index", "function_word_ratio", "discourse_marker_rate",
        "trigram_repetition_rate", "avg_word_len", "comma_rate",
        "semicolon_colon_rate", "sent_initial_repeat_rate",
    ]
    X_stylo = np.array([[row[k] for k in stylo_keys] for row in stylo_rows], dtype=np.float64)

    # Extract LM statistical features (distilgpt2: perplexity, entropy, GLTR, Fast-DetectGPT curvature)
    print("[EvalAI] Running distilgpt2 statistical LM + Fast-DetectGPT curvature analysis...", flush=True)
    lm = LMStatisticalAnalyzer(model_name="distilgpt2")
    lm_rows: List[Dict[str, float]] = []
    t_lm0 = time.perf_counter()
    for d_i, txt in enumerate(cleaned_texts):
        lm_rows.append(lm.analyze(txt))
        if (d_i + 1) % 250 == 0:
            print(f"  [LM] {d_i + 1}/{len(cleaned_texts)} docs", flush=True)
    lm_ms = ((time.perf_counter() - t_lm0) * 1000.0) / max(1, len(docs))
    print(f"  -> Finished distilgpt2 LM ({lm_ms:.2f} ms/doc)", flush=True)
    lm_keys = [
        "lm_perplexity", "mean_log_prob", "mean_token_entropy", "surprisal_std",
        "gltr_top10", "gltr_top100", "gltr_top1000", "mean_log_rank", "fast_detect_curvature",
    ]
    X_lm = np.array([[row[k] for k in lm_keys] for row in lm_rows], dtype=np.float64)

    # Score neural detectors
    neural_probs: Dict[str, np.ndarray] = {}
    neural_latencies: Dict[str, float] = {}
    for m_name in NEURAL_CANDIDATES:
        p, ms = score_neural_candidate(m_name, cleaned_texts)
        neural_probs[m_name] = p
        neural_latencies[m_name] = ms

    # Load TS baseline matched by doc_id
    ts_raw = json.loads((DATA_DIR / "baseline_ts_predictions.json").read_text(encoding="utf-8"))
    ts_map = {r["doc_id"]: float(r["ai_prob"]) for r in ts_raw["ai_predictions"]}
    p_ts = np.array([ts_map[d["doc_id"]] for d in docs], dtype=np.float64)

    # Ablation Models via strictly grouped 5-fold OOF
    p_stylo_oof, _ = group_kfold_oof(X_stylo, y, groups, c_val=0.3)
    p_lm_oof, _ = group_kfold_oof(X_lm, y, groups, c_val=0.3)

    # Log-odds (logit) features for neural candidates so logistic calibration acts as proper logit stacking
    def to_logit(p: np.ndarray) -> np.ndarray:
        clipped = np.clip(p, 1e-4, 1.0 - 1e-4)
        return np.log(clipped / (1.0 - clipped))

    X_neural_2 = np.column_stack([
        to_logit(neural_probs["Hello-SimpleAI/chatgpt-detector-roberta"]),
        to_logit(neural_probs["fakespot-ai/roberta-base-ai-text-detection-v1"]),
    ])
    X_neural_3 = np.column_stack([
        X_neural_2,
        to_logit(neural_probs["openai-community/roberta-base-openai-detector"]),
    ])
    p_neural2_oof, _ = group_kfold_oof(X_neural_2, y, groups, c_val=0.5)
    p_neural3_oof, _ = group_kfold_oof(X_neural_3, y, groups, c_val=0.5)

    # Full Hybrid Stack: Neural logits (top 2) + LM curvature/GLTR/entropy + Stylometry
    hybrid_feature_names = (
        ["logit_chatgpt_detector", "logit_fakespot"]
        + lm_keys
        + stylo_keys
    )
    X_hybrid = np.hstack([X_neural_2, X_lm, X_stylo])
    p_hybrid_oof, hybrid_artifacts = group_kfold_oof(X_hybrid, y, groups, c_val=0.25)

    # Neural + LM only (ablation without stylometry)
    X_neural_lm = np.hstack([X_neural_2, X_lm])
    p_neural_lm_oof, _ = group_kfold_oof(X_neural_lm, y, groups, c_val=0.3)

    candidates: Dict[str, Tuple[np.ndarray, float]] = {
        "Legacy_TS_Baseline": (p_ts, 0.2),
        "Stylometry_Only_OOF": (p_stylo_oof, stylo_ms),
        "Statistical_LM_Curvature_GLTR_OOF": (p_lm_oof, lm_ms),
        "Neural_HelloSimpleAI_Raw": (neural_probs["Hello-SimpleAI/chatgpt-detector-roberta"], neural_latencies["Hello-SimpleAI/chatgpt-detector-roberta"]),
        "Neural_Fakespot_Raw": (neural_probs["fakespot-ai/roberta-base-ai-text-detection-v1"], neural_latencies["fakespot-ai/roberta-base-ai-text-detection-v1"]),
        "Neural_OpenAI_RoBERTa_Raw": (neural_probs["openai-community/roberta-base-openai-detector"], neural_latencies["openai-community/roberta-base-openai-detector"]),
        "Neural_2Model_Stack_OOF": (p_neural2_oof, round(neural_latencies["Hello-SimpleAI/chatgpt-detector-roberta"] + neural_latencies["fakespot-ai/roberta-base-ai-text-detection-v1"], 2)),
        "Neural_3Model_Stack_OOF": (p_neural3_oof, round(sum(neural_latencies.values()), 2)),
        "Neural_Plus_LM_Curvature_OOF": (p_neural_lm_oof, round(lm_ms + neural_latencies["Hello-SimpleAI/chatgpt-detector-roberta"] + neural_latencies["fakespot-ai/roberta-base-ai-text-detection-v1"], 2)),
        "Full_Hybrid_Stack_OOF": (p_hybrid_oof, round(stylo_ms + lm_ms + neural_latencies["Hello-SimpleAI/chatgpt-detector-roberta"] + neural_latencies["fakespot-ai/roberta-base-ai-text-detection-v1"], 2)),
    }

    report: Dict[str, Any] = {
        "n_docs": int(len(docs)),
        "models": {},
        "subgroup_breakdown": {},
        "threshold_sensitivity": {},
        "calibration_artifact": {
            "version": "ai_calibration_v1",
            "neural_models": [
                "Hello-SimpleAI/chatgpt-detector-roberta",
                "fakespot-ai/roberta-base-ai-text-detection-v1",
            ],
            "lm_model": "distilgpt2",
            "feature_names": hybrid_feature_names,
            "scaler_mean": hybrid_artifacts["mean"],
            "scaler_scale": hybrid_artifacts["scale"],
            "weights": hybrid_artifacts["coef"],
            "intercept": hybrid_artifacts["intercept"],
        },
    }

    print("\n=== CANDIDATE & ABLATION BENCHMARK RESULTS (n=%d, GroupKFold=5) ===" % len(docs))
    print(f"{'Model':36s} {'Acc':>6s} {'Prec':>6s} {'Rec':>6s} {'F1':>6s} {'ROC':>6s} {'PR':>6s} {'FPR':>6s} {'FNR':>6s} {'Brier':>6s} {'ECE':>6s} {'ms/doc':>7s}")
    for name, (probs, ms) in candidates.items():
        m = summarize_metrics(y, probs, threshold=0.5)
        # Academic human FPR specifically on OpenAlex Pre-2021
        oa_mask = datasets == "OpenAlex_Pre2021"
        oa_fpr = float((probs[oa_mask] >= 0.5).mean()) if oa_mask.any() else 0.0
        # Paraphrase attack recall on RAID paraphrase
        para_mask = (datasets == "RAID") & (attacks == "paraphrase") & (y == 1)
        para_rec = float((probs[para_mask] >= 0.5).mean()) if para_mask.any() else 0.0
        m["openalex_pre2021_fpr"] = round(oa_fpr, 4)
        m["raid_paraphrase_recall"] = round(para_rec, 4)
        m["latency_ms_per_doc"] = ms
        report["models"][name] = m
        print(
            f"{name:36s} {m['accuracy']:6.4f} {m['precision']:6.4f} {m['recall']:6.4f} "
            f"{m['f1']:6.4f} {m['roc_auc']:6.4f} {m['pr_auc']:6.4f} {m['fpr']:6.4f} "
            f"{m['fnr']:6.4f} {m['brier']:6.4f} {m['ece']:6.4f} {ms:7.1f}"
        )

    # Subgroup breakdown for Full Hybrid vs Legacy vs Top Neural
    for key_model, probs in [
        ("Full_Hybrid_Stack_OOF", p_hybrid_oof),
        ("Neural_Fakespot_Raw", neural_probs["fakespot-ai/roberta-base-ai-text-detection-v1"]),
        ("Neural_HelloSimpleAI_Raw", neural_probs["Hello-SimpleAI/chatgpt-detector-roberta"]),
        ("Legacy_TS_Baseline", p_ts),
    ]:
        sub: Dict[str, Any] = {}
        for ds in sorted(set(datasets)):
            mask = datasets == ds
            sub[f"dataset:{ds}"] = {
                "n": int(mask.sum()),
                "fpr": round(float(((probs[mask] >= 0.5) & (y[mask] == 0)).sum() / max(1, (y[mask] == 0).sum())), 4),
                "fnr": round(float(((probs[mask] < 0.5) & (y[mask] == 1)).sum() / max(1, (y[mask] == 1).sum())), 4),
                "roc_auc": round(float(roc_auc_score(y[mask], probs[mask])), 4) if len(np.unique(y[mask])) > 1 else None,
            }
        for gen in sorted(set(generators)):
            mask = generators == gen
            if mask.sum() < 5:
                continue
            sub[f"generator:{gen}"] = {
                "n": int(mask.sum()),
                "positive_rate_at_0.5": round(float((probs[mask] >= 0.5).mean()), 4),
                "mean_prob": round(float(probs[mask].mean()), 4),
            }
        for atk in sorted(set(attacks)):
            mask = (datasets == "RAID") & (attacks == atk) & (y == 1)
            if mask.any():
                sub[f"raid_attack:{atk}"] = {
                    "n": int(mask.sum()),
                    "recall_at_0.5": round(float((probs[mask] >= 0.5).mean()), 4),
                    "mean_prob": round(float(probs[mask].mean()), 4),
                }
        report["subgroup_breakdown"][key_model] = sub

    # Threshold sensitivity for Full Hybrid Stack
    for thr in (0.30, 0.40, 0.50, 0.60, 0.70, 0.80):
        report["threshold_sensitivity"][str(thr)] = summarize_metrics(y, p_hybrid_oof, threshold=thr)

    out_report = DATA_DIR / "ai_candidate_benchmark_results.json"
    out_report.write_text(json.dumps(report, indent=2), encoding="utf-8")

    cal_dir = ROOT_DIR / "detection" / "models"
    cal_dir.mkdir(parents=True, exist_ok=True)
    cal_path = cal_dir / "ai_calibration_v1.json"
    cal_path.write_text(json.dumps(report["calibration_artifact"], indent=2), encoding="utf-8")

    print(f"\nSaved benchmark report -> {out_report}")
    print(f"Saved calibrated model weights -> {cal_path}")


if __name__ == "__main__":
    main()
