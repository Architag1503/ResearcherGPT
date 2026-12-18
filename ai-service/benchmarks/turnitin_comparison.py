"""
Stage 7: Turnitin Comparative Evaluation & Controlled Academic Dataset Framework.

Builds an 8-category controlled academic evaluation suite (40 documents) using held-out
ground-truth texts and supports comparing ResearcherGPT AI & Plagiarism scores against
legally obtained user-supplied Turnitin reports (`--turnitin-csv` or `--turnitin-json`).

IMPORTANT:
- Turnitin scores are treated strictly as an external comparative reference, NOT ground truth.
- Never fabricates Turnitin scores; if no external report file is passed, outputs
  ResearcherGPT metrics across all 8 origin categories alongside the structured template
  ready for pairing Turnitin scores.
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

os.environ.setdefault("USE_TF", "0")
os.environ.setdefault("TRANSFORMERS_NO_TF", "1")
os.environ.setdefault("HF_HUB_OFFLINE", "1")

import numpy as np
from scipy.stats import spearmanr

ROOT_DIR = Path(__file__).resolve().parents[1]
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from detection.integrity_service import AcademicIntegrityService

DATA_DIR = Path(__file__).resolve().parent / "data"


def build_controlled_dataset() -> List[Dict[str, Any]]:
    ai_bench = json.loads((DATA_DIR / "ai_detection_benchmark.json").read_text(encoding="utf-8"))
    plag_bench = json.loads((DATA_DIR / "plagiarism_benchmark.json").read_text(encoding="utf-8"))

    # Use tail items not used in plagiarism corpus [60:] so sources don't overlap unless intended
    human_oa = [d for d in ai_bench if d["dataset"] == "OpenAlex_Pre2021"]
    ai_raid = [d for d in ai_bench if d["dataset"] == "RAID" and d["label"] == 1 and d["attack"] == "none"]
    ai_para = [d for d in ai_bench if d["dataset"] == "RAID" and d["attack"] == "paraphrase"]
    hc3_h = [d for d in ai_bench if d["dataset"] == "HC3" and d["label"] == 0]
    hc3_a = [d for d in ai_bench if d["dataset"] == "HC3" and d["label"] == 1]

    sources = plag_bench["corpus_sources"]
    cases = plag_bench["test_cases"]

    controlled: List[Dict[str, Any]] = []

    # 1. Human academic documents (5)
    for i in range(5):
        doc = human_oa[80 + i]
        controlled.append({
            "doc_id": f"ctrl_human_{i}",
            "origin": "human_academic",
            "source_dataset": "OpenAlex_Pre2021",
            "generator": "human_pre2021",
            "editing_history": "unedited",
            "ground_truth_ai": 0,
            "ground_truth_plagiarism": 0,
            "title": doc.get("title", "Human Academic Paper"),
            "text": f"{doc['text']} {human_oa[90 + i]['text']}",
            "references": [],
        })

    # 2. Pure AI academic documents (5)
    for i in range(5):
        a1 = ai_raid[i % len(ai_raid)]
        a2 = hc3_a[i % len(hc3_a)]
        controlled.append({
            "doc_id": f"ctrl_ai_pure_{i}",
            "origin": "ai_pure",
            "source_dataset": f"{a1['dataset']}+{a2['dataset']}",
            "generator": a1["generator"],
            "editing_history": "unedited_ai",
            "ground_truth_ai": 1,
            "ground_truth_plagiarism": 0,
            "title": a1.get("title") or "AI Generated Paper",
            "text": f"{a1['text']} {a2['text']}",
            "references": [],
        })

    # 3. Human-edited AI documents (5)
    for i in range(5):
        a_s = [s.strip() for s in ai_raid[(5 + i) % len(ai_raid)]["text"].split(". ") if len(s.split()) > 6]
        h_s = [s.strip() for s in human_oa[100 + i]["text"].split(". ") if len(s.split()) > 6]
        interleaved = []
        for j in range(max(len(a_s), len(h_s))):
            if j < len(a_s):
                interleaved.append(a_s[j])
            if j < len(h_s) and j % 2 == 0:
                interleaved.append(h_s[j])
        controlled.append({
            "doc_id": f"ctrl_ai_edited_{i}",
            "origin": "ai_human_edited",
            "source_dataset": "RAID+OpenAlex_Pre2021",
            "generator": ai_raid[(5 + i) % len(ai_raid)]["generator"],
            "editing_history": "human_post_edited_approx_35pct",
            "ground_truth_ai": 1,
            "ground_truth_plagiarism": 0,
            "title": "Human-Edited AI Draft",
            "text": ". ".join(interleaved) + ".",
            "references": [],
        })

    # 4. AI-polished human documents (5) — majority human academic prose with brief LLM paraphrase tail
    for i in range(5):
        h1 = human_oa[105 + i]["text"]
        h2 = hc3_h[10 + i]["text"]
        p_tail = ai_para[i % len(ai_para)]["text"][:180] if ai_para else "In conclusion, these findings offer clarity."
        controlled.append({
            "doc_id": f"ctrl_human_polished_{i}",
            "origin": "human_ai_polished",
            "source_dataset": "OpenAlex_Pre2021+HC3",
            "generator": "human_with_light_llm_polish",
            "editing_history": "ai_light_copyedit_15pct",
            "ground_truth_ai": 0,
            "ground_truth_plagiarism": 0,
            "title": "AI-Polished Human Manuscript",
            "text": f"{h1}\n\n{h2}\n\n{p_tail}",
            "references": [],
        })

    # 5. Paraphrased / Patchwritten unattributed plagiarism (5)
    patch_cases = [c for c in cases if c["category"] == "patchwriting"][:5]
    for i, tc in enumerate(patch_cases):
        controlled.append({
            "doc_id": f"ctrl_paraphrased_plag_{i}",
            "origin": "paraphrased_plagiarism",
            "source_dataset": "OpenAlex_Corpus_Patchwriting",
            "generator": "human_patchwritten",
            "editing_history": "unattributed_patchwriting",
            "ground_truth_ai": 0,
            "ground_truth_plagiarism": 1,
            "title": f"Patchwritten {tc['case_id']}",
            "text": tc["query_text"],
            "references": tc["references"],
        })

    # 6. Properly cited quotations (5)
    quote_cases = [c for c in cases if c["category"] == "properly_quoted"][:5]
    for i, tc in enumerate(quote_cases):
        controlled.append({
            "doc_id": f"ctrl_cited_quotes_{i}",
            "origin": "cited_quotations",
            "source_dataset": "OpenAlex_Corpus_Quoted",
            "generator": "human",
            "editing_history": "properly_quoted_and_cited",
            "ground_truth_ai": 0,
            "ground_truth_plagiarism": 0,
            "title": f"Quoted {tc['case_id']}",
            "text": tc["query_text"],
            "references": tc["references"],
        })

    # 7. References / Bibliography heavy academic manuscripts (5)
    for i in range(5):
        h1 = human_oa[115 + i]["text"]
        refs = [f"[{r_i + 1}] {s['authors'][0] if s['authors'] else 'Author'}, \"{s['title']}\", {s['year']}." for r_i, s in enumerate(sources[i * 3 : i * 3 + 4])]
        body = f"{h1}\n\nReferences\n" + "\n".join(refs)
        controlled.append({
            "doc_id": f"ctrl_references_{i}",
            "origin": "references_and_bibliography",
            "source_dataset": "OpenAlex_Pre2021",
            "generator": "human_pre2021",
            "editing_history": "includes_reference_section",
            "ground_truth_ai": 0,
            "ground_truth_plagiarism": 0,
            "title": "Human Paper With References",
            "text": body,
            "references": refs,
        })

    # 8. Mixed authorship documents (5) — half human, half AI
    for i in range(5):
        h1 = human_oa[125 + i]["text"]
        a1 = ai_raid[(15 + i) % len(ai_raid)]["text"]
        controlled.append({
            "doc_id": f"ctrl_mixed_{i}",
            "origin": "mixed_authorship",
            "source_dataset": "OpenAlex_Pre2021+RAID",
            "generator": f"mixed:{ai_raid[(15 + i) % len(ai_raid)]['generator']}",
            "editing_history": "50_human_50_ai_sections",
            "ground_truth_ai": 1,
            "ground_truth_plagiarism": 0,
            "title": "Mixed Authorship Paper",
            "text": f"{h1}\n\n{a1}",
            "references": [],
        })

    return controlled


def load_turnitin_scores(path: Optional[Path]) -> Dict[str, Dict[str, Optional[float]]]:
    if not path or not path.exists():
        return {}
    if path.suffix.lower() == ".json":
        rows = json.loads(path.read_text(encoding="utf-8"))
    else:
        with path.open("r", encoding="utf-8") as fh:
            rows = list(csv.DictReader(fh))
    out: Dict[str, Dict[str, Optional[float]]] = {}
    for r in rows:
        did = str(r.get("doc_id") or "").strip()
        if not did:
            continue
        ai_v = r.get("turnitin_ai_score")
        sim_v = r.get("turnitin_similarity_score")
        out[did] = {
            "turnitin_ai_score": float(ai_v) if ai_v not in (None, "", "null") else None,
            "turnitin_similarity_score": float(sim_v) if sim_v not in (None, "", "null") else None,
        }
    return out


def compute_turnitin_delta(records: List[Dict[str, Any]], key_rgpt: str, key_tii: str, flag_thr: float = 20.0) -> Optional[Dict[str, Any]]:
    paired = [(r[key_rgpt], r[key_tii], r) for r in records if r.get(key_tii) is not None and r.get(key_rgpt) is not None]
    if not paired:
        return None
    rgpt = np.array([x[0] for x in paired], dtype=float)
    tii = np.array([x[1] for x in paired], dtype=float)
    diff = rgpt - tii
    rho = float(spearmanr(rgpt, tii).statistic) if len(paired) >= 3 and np.std(tii) > 0 and np.std(rgpt) > 0 else None
    agree = float(np.mean((rgpt >= flag_thr) == (tii >= flag_thr)))
    return {
        "n_paired": len(paired),
        "mae": round(float(np.mean(np.abs(diff))), 2),
        "mean_signed_error": round(float(np.mean(diff)), 2),
        "max_abs_diff": round(float(np.max(np.abs(diff))), 2),
        "spearman_rho": round(rho, 4) if rho is not None else None,
        "agreement_at_threshold_pct": round(agree * 100.0, 2),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Turnitin Controlled Comparative Evaluation")
    parser.add_argument("--turnitin-reports", type=str, default=None, help="Optional CSV or JSON containing doc_id, turnitin_ai_score, turnitin_similarity_score")
    args = parser.parse_args()

    controlled = build_controlled_dataset()
    (DATA_DIR / "turnitin_controlled_dataset.json").write_text(json.dumps(controlled, indent=2), encoding="utf-8")

    plag_bench = json.loads((DATA_DIR / "plagiarism_benchmark.json").read_text(encoding="utf-8"))
    sources = plag_bench["corpus_sources"]
    tii_map = load_turnitin_scores(Path(args.turnitin_reports)) if args.turnitin_reports else {}

    service = AcademicIntegrityService()
    records: List[Dict[str, Any]] = []

    print(f"[TurnitinEval] Analyzing {len(controlled)} controlled documents across 8 origin categories...")
    for item in controlled:
        res = service.analyze_document(
            title=item["title"],
            full_text=item["text"],
            references=item["references"],
            local_sources=sources,
            enable_external_lookup=False,
        )
        tii = tii_map.get(item["doc_id"], {})
        records.append({
            "doc_id": item["doc_id"],
            "origin": item["origin"],
            "source_dataset": item["source_dataset"],
            "generator": item["generator"],
            "editing_history": item["editing_history"],
            "ground_truth_ai": item["ground_truth_ai"],
            "ground_truth_plagiarism": item["ground_truth_plagiarism"],
            "rgpt_ai_coverage_pct": res["aiAnalysis"]["ai_text_coverage_pct"],
            "rgpt_ai_probability_pct": res["aiAnalysis"]["ai_likelihood_probability"],
            "rgpt_ai_abstained": res["aiAnalysis"]["abstained"],
            "rgpt_ai_classification": res["aiAnalysis"]["classification"],
            "rgpt_similarity_pct": res["plagiarismAnalysis"]["unattributed_plagiarism_pct"],
            "rgpt_quoted_excluded_pct": res["plagiarismAnalysis"]["properly_quoted_pct"],
            "turnitin_ai_score": tii.get("turnitin_ai_score"),
            "turnitin_similarity_score": tii.get("turnitin_similarity_score"),
            "model_versions": res["technicalSummary"]["model_versions"],
        })

    by_origin: Dict[str, Any] = {}
    for org in sorted(set(r["origin"] for r in records)):
        sub = [r for r in records if r["origin"] == org]
        by_origin[org] = {
            "n": len(sub),
            "mean_ai_coverage_pct": round(float(np.mean([r["rgpt_ai_coverage_pct"] for r in sub])), 2),
            "mean_ai_prob_pct": round(float(np.mean([r["rgpt_ai_probability_pct"] for r in sub])), 2),
            "mean_similarity_pct": round(float(np.mean([r["rgpt_similarity_pct"] for r in sub])), 2),
            "mean_quoted_excluded_pct": round(float(np.mean([r["rgpt_quoted_excluded_pct"] for r in sub])), 2),
            "abstained_count": sum(1 for r in sub if r["rgpt_ai_abstained"]),
        }

    report = {
        "n_documents": len(records),
        "turnitin_ai_comparison": compute_turnitin_delta(records, "rgpt_ai_coverage_pct", "turnitin_ai_score", flag_thr=20.0),
        "turnitin_similarity_comparison": compute_turnitin_delta(records, "rgpt_similarity_pct", "turnitin_similarity_score", flag_thr=15.0),
        "by_origin": by_origin,
        "documents": records,
    }

    print("\n=== CONTROLLED 8-CATEGORY EVALUATION SUMMARY ===")
    for org, st in by_origin.items():
        print(
            f"  {org:28s} n={st['n']} | AI_cov={st['mean_ai_coverage_pct']:5.1f}% "
            f"(prob={st['mean_ai_prob_pct']:5.1f}%, abstain={st['abstained_count']}) | "
            f"Unattrib_Sim={st['mean_similarity_pct']:5.1f}% (Quoted_Excl={st['mean_quoted_excluded_pct']:5.1f}%)"
        )

    out_path = DATA_DIR / "turnitin_comparative_results.json"
    out_path.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(f"\nSaved controlled comparative report -> {out_path}")


if __name__ == "__main__":
    main()
