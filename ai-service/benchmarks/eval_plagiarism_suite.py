"""
End-to-End Offline Evaluation of Upgraded Engine B (PlagiarismDetector) vs Legacy TS Baseline
on `plagiarism_benchmark.json` (50 labeled cases across 5 categories:
direct_plagiarism, patchwriting, uncited_paraphrase, properly_quoted, clean_or_hard_negative).

Measures:
- Case-level Precision, Recall, F1 (flagging plagiarism when expected_plagiarism=True vs False)
- Properly-quoted False Positive Rate
- Source Attribution Accuracy (Precision@1, MRR, nDCG@3)
- Category-wise Mean Reported Unattributed Plagiarism % vs Properly Quoted %
- Latency (ms/doc)
"""
from __future__ import annotations

import json
import math
import os
import sys
import time
from pathlib import Path
from typing import Any, Dict, List

os.environ.setdefault("USE_TF", "0")
os.environ.setdefault("TRANSFORMERS_NO_TF", "1")
os.environ.setdefault("HF_HUB_OFFLINE", "1")

import numpy as np
from sklearn.metrics import accuracy_score, f1_score, precision_score, recall_score

ROOT_DIR = Path(__file__).resolve().parents[1]
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from detection.plagiarism_detector import PlagiarismDetector

DATA_DIR = Path(__file__).resolve().parent / "data"


def main() -> None:
    bench = json.loads((DATA_DIR / "plagiarism_benchmark.json").read_text(encoding="utf-8"))
    ts_raw = json.loads((DATA_DIR / "baseline_ts_predictions.json").read_text(encoding="utf-8"))
    sources = bench["corpus_sources"]
    cases = bench["test_cases"]

    detector = PlagiarismDetector()
    y_true = []
    y_pred_new = []
    y_pred_old = []
    mrr_list = []
    p_at_1_list = []
    ndcg_list = []
    latencies = []
    case_logs = []

    ts_by_case = {r["case_id"]: r for r in ts_raw["plagiarism_predictions"]}

    print(f"[EvalPlagSuite] Running Engine B on {len(cases)} labeled plagiarism/attribution cases...")
    for tc in cases:
        t0 = time.perf_counter()
        res = detector.analyze(
            title=f"Case {tc['case_id']}",
            sections=[{"title": "Body", "content": tc["query_text"]}],
            references=tc["references"],
            local_sources=sources,
            enable_external_lookup=False,
        )
        ms = (time.perf_counter() - t0) * 1000.0
        latencies.append(ms)

        exp = bool(tc["expected_plagiarism"])
        y_true.append(1 if exp else 0)
        # Flag as plagiarism if unattributed coverage >= 5.0%
        y_pred_new.append(1 if res["unattributed_plagiarism_pct"] >= 5.0 else 0)
        ts_r = ts_by_case[tc["case_id"]]
        y_pred_old.append(1 if ts_r["overall_score"] >= 5.0 else 0)

        # Source attribution metrics for positive plagiarism cases
        if exp and tc.get("expected_source_id"):
            exp_src = tc["expected_source_id"]
            ranked_ids = [s["source_id"] for s in res["top_sources"]]
            p_at_1_list.append(1.0 if ranked_ids and ranked_ids[0] == exp_src else 0.0)
            rr = 0.0
            ndcg = 0.0
            for rank_i, sid in enumerate(ranked_ids[:5], start=1):
                if sid == exp_src:
                    rr = 1.0 / rank_i
                    ndcg = 1.0 / math.log2(rank_i + 1)
                    break
            mrr_list.append(rr)
            ndcg_list.append(ndcg)

        case_logs.append({
            "case_id": tc["case_id"],
            "category": tc["category"],
            "expected_plagiarism": exp,
            "new_unattributed_pct": res["unattributed_plagiarism_pct"],
            "new_exact_pct": res["exact_match_pct"],
            "new_paraphrase_pct": res["paraphrase_match_pct"],
            "new_quoted_pct": res["properly_quoted_pct"],
            "old_overall_pct": ts_r["overall_score"],
            "old_exact_pct": ts_r["exact_match_score"],
            "old_sem_pct": ts_r["semantic_score"],
            "expected_source_id": tc.get("expected_source_id"),
            "top_predicted_source_id": res["top_sources"][0]["source_id"] if res["top_sources"] else None,
        })

    def _binary_summary(y_t, y_p):
        return {
            "accuracy": round(float(accuracy_score(y_t, y_p)), 4),
            "precision": round(float(precision_score(y_t, y_p, zero_division=0)), 4),
            "recall": round(float(recall_score(y_t, y_p, zero_division=0)), 4),
            "f1": round(float(f1_score(y_t, y_p, zero_division=0)), 4),
        }

    by_cat: Dict[str, Any] = {}
    for cat in sorted(set(c["category"] for c in case_logs)):
        sub = [c for c in case_logs if c["category"] == cat]
        by_cat[cat] = {
            "n": len(sub),
            "new_unattributed_mean_pct": round(float(np.mean([x["new_unattributed_pct"] for x in sub])), 2),
            "new_quoted_mean_pct": round(float(np.mean([x["new_quoted_pct"] for x in sub])), 2),
            "old_overall_mean_pct": round(float(np.mean([x["old_overall_pct"] for x in sub])), 2),
            "new_flag_rate": round(float(np.mean([1 if x["new_unattributed_pct"] >= 5.0 else 0 for x in sub])), 4),
            "old_flag_rate": round(float(np.mean([1 if x["old_overall_pct"] >= 5.0 else 0 for x in sub])), 4),
        }

    summary = {
        "n_cases": len(cases),
        "legacy_ts": _binary_summary(y_true, y_pred_old),
        "engine_b_v2": {
            **_binary_summary(y_true, y_pred_new),
            "source_precision_at_1": round(float(np.mean(p_at_1_list)), 4) if p_at_1_list else 0.0,
            "source_mrr": round(float(np.mean(mrr_list)), 4) if mrr_list else 0.0,
            "source_ndcg_at_5": round(float(np.mean(ndcg_list)), 4) if ndcg_list else 0.0,
            "avg_latency_ms": round(float(np.mean(latencies)), 2),
        },
        "by_category": by_cat,
        "cases": case_logs,
    }

    print("\n=== PLAGIARISM & ATTRIBUTION SUITE (n=%d) ===" % len(cases))
    print("Legacy TS :", summary["legacy_ts"])
    print("Engine B  :", summary["engine_b_v2"])
    for cat, st in by_cat.items():
        print(
            f"  {cat:24s} n={st['n']:2d} | NEW unattrib={st['new_unattributed_mean_pct']:5.2f}% "
            f"(quoted={st['new_quoted_mean_pct']:5.2f}%, flag={st['new_flag_rate']:.2f}) | "
            f"OLD overall={st['old_overall_mean_pct']:5.2f}% (flag={st['old_flag_rate']:.2f})"
        )

    out_path = DATA_DIR / "plagiarism_suite_results.json"
    out_path.write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(f"Saved plagiarism suite results -> {out_path}")


if __name__ == "__main__":
    main()
