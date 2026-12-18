"""
Collects stratified, real public benchmark samples for independent, zero-leakage
evaluation of AI content detection and academic plagiarism / paraphrase matching:
1. RAID (liamdugan/raid) academic abstracts across multiple generators (human, GPT-4, ChatGPT,
   Llama-Chat, Mistral-Chat, Cohere) and adversarial attacks (none, paraphrase, synonym).
2. HC3 (Hello-SimpleAI/HC3) CS/Wiki/OpenQA human vs ChatGPT responses.
3. dmitva/human_ai_generated_text longer multi-paragraph essays.
4. Pre-2021 OpenAlex academic papers (100% pre-LLM human scholarly ground truth).
5. PAWS (google-research-datasets/paws) adversarial paraphrase vs same-vocabulary non-paraphrase pairs.
6. Controlled Academic Plagiarism & Attribution Suite built from pre-2021 scholarly corpus + PAWS.
"""
import json
import random
import time
from pathlib import Path
from typing import Any, Dict, List
import requests

OUT_DIR = Path(__file__).resolve().parent / "data"
OUT_DIR.mkdir(parents=True, exist_ok=True)


def fetch_hf_rows(dataset: str, config: str, split: str, offset: int = 0, length: int = 100) -> List[Dict[str, Any]]:
    url = "https://datasets-server.huggingface.co/rows"
    for attempt in range(4):
        time.sleep(1.3 + attempt * 2.0)
        res = requests.get(
            url,
            params={"dataset": dataset, "config": config, "split": split, "offset": offset, "length": min(length, 100)},
            timeout=30,
        )
        if res.status_code == 429:
            retry_after = float(res.headers.get("Retry-After", 4 + attempt * 4))
            print(f"  [RateLimit] 429 from HF; sleeping {retry_after:.1f}s...")
            time.sleep(retry_after)
            continue
        res.raise_for_status()
        return [r["row"] for r in res.json().get("rows", [])]
    res.raise_for_status()
    return []


def collect_hc3(limit_per_file: int = 120) -> List[Dict[str, Any]]:
    print("[BenchData] Collecting HC3 (wiki_csai.jsonl + open_qa.jsonl)...")
    samples: List[Dict[str, Any]] = []
    for fname in ("wiki_csai.jsonl", "open_qa.jsonl"):
        try:
            url = f"https://huggingface.co/datasets/Hello-SimpleAI/HC3/resolve/main/{fname}"
            res = requests.get(url, timeout=30)
            if res.status_code != 200:
                print(f"  [WARN] HC3 {fname} returned {res.status_code}")
                continue
            count = 0
            for idx, line in enumerate(res.text.splitlines()):
                if count >= limit_per_file:
                    break
                if not line.strip():
                    continue
                r = json.loads(line)
                q_id = f"hc3_{fname}_{idx}"
                h_list = r.get("human_answers") or []
                a_list = r.get("chatgpt_answers") or []
                if h_list and a_list:
                    h = str(h_list[0]).strip()
                    a = str(a_list[0]).strip()
                    if len(h.split()) >= 50 and len(a.split()) >= 50:
                        samples.append({
                            "doc_id": f"{q_id}_h",
                            "group_id": q_id,
                            "dataset": "HC3",
                            "domain": fname.replace(".jsonl", ""),
                            "label": 0,
                            "generator": "human",
                            "attack": "none",
                            "text": h,
                        })
                        samples.append({
                            "doc_id": f"{q_id}_a",
                            "group_id": q_id,
                            "dataset": "HC3",
                            "domain": fname.replace(".jsonl", ""),
                            "label": 1,
                            "generator": "chatgpt",
                            "attack": "none",
                            "text": a,
                        })
                        count += 1
        except Exception as e:
            print(f"  [WARN] HC3 {fname} failed: {e}")
    print(f"  -> {len(samples)} HC3 samples")
    return samples


def collect_raid_abstracts() -> List[Dict[str, Any]]:
    print("[BenchData] Collecting targeted RAID abstracts (clean + paraphrase/synonym attacks)...")
    samples: List[Dict[str, Any]] = []
    seen_ids = set()
    buckets: Dict[str, int] = {}
    target_models = {"human", "gpt4", "chatgpt", "llama-chat", "mistral-chat", "gpt3", "cohere", "cohere-chat"}
    target_attacks = {"none", "paraphrase", "synonym"}
    max_per_bucket = 30

    # Probed block offsets in liamdugan/raid train split (abstracts span 0..690k)
    offsets = [0, 140000, 280000, 282000, 420000, 422000, 315000, 385000, 1500, 25000, 495000]
    for off in offsets:
        try:
            rows = fetch_hf_rows("liamdugan/raid", "raid", "train", offset=off, length=80)
        except Exception as e:
            print(f"  [WARN] RAID offset {off} failed: {e}")
            continue
        for r in rows:
            if r.get("domain") != "abstracts":
                continue
            model = str(r.get("model") or "").strip()
            attack = str(r.get("attack") or "none").strip()
            if model not in target_models or attack not in target_attacks:
                continue
            key = f"{model}_{attack}"
            if buckets.get(key, 0) >= max_per_bucket:
                continue
            txt = (r.get("generation") or "").strip()
            if len(txt.split()) < 60:
                continue
            rid = str(r.get("id") or "")
            if rid in seen_ids:
                continue
            seen_ids.add(rid)
            buckets[key] = buckets.get(key, 0) + 1
            title_group = str(r.get("source_id") or r.get("title") or rid)
            samples.append({
                "doc_id": f"raid_{rid}",
                "group_id": f"raid_{title_group}",
                "dataset": "RAID",
                "domain": "abstracts",
                "label": 0 if model == "human" else 1,
                "generator": model,
                "attack": attack,
                "title": r.get("title") or "",
                "text": txt,
            })

    print(f"  -> {len(samples)} RAID samples; breakdown={buckets}")
    return samples


def collect_dmitva_essays(target_pairs: int = 80) -> List[Dict[str, Any]]:
    print("[BenchData] Collecting dmitva/human_ai_generated_text long-form essays...")
    samples: List[Dict[str, Any]] = []
    try:
        rows = fetch_hf_rows("dmitva/human_ai_generated_text", "default", "train", offset=0, length=100)
        rows += fetch_hf_rows("dmitva/human_ai_generated_text", "default", "train", offset=100, length=100)
    except Exception as e:
        print(f"  [WARN] dmitva dataset failed: {e}")
        return samples

    count = 0
    for idx, r in enumerate(rows):
        if count >= target_pairs:
            break
        h = str(r.get("human_text") or "").strip()
        a = str(r.get("ai_text") or "").strip()
        if len(h.split()) >= 160 and len(a.split()) >= 160:
            gid = f"dmitva_{r.get('id', idx)}"
            samples.append({
                "doc_id": f"{gid}_h",
                "group_id": gid,
                "dataset": "Dmitva_Essays",
                "domain": "academic_essay",
                "label": 0,
                "generator": "human",
                "attack": "none",
                "text": h,
            })
            samples.append({
                "doc_id": f"{gid}_a",
                "group_id": gid,
                "dataset": "Dmitva_Essays",
                "domain": "academic_essay",
                "label": 1,
                "generator": "llm_essay",
                "attack": "none",
                "text": a,
            })
            count += 1
    print(f"  -> {len(samples)} Dmitva essay samples")
    return samples


def reconstruct_openalex_abstract(inv: Dict[str, List[int]] | None) -> str:
    if not inv:
        return ""
    words = []
    for w, pos_list in inv.items():
        for pos in pos_list:
            words.append((pos, w))
    words.sort(key=lambda x: x[0])
    return " ".join(w for _, w in words)


def collect_pre2021_openalex() -> List[Dict[str, Any]]:
    print("[BenchData] Collecting pre-2021 OpenAlex academic papers (guaranteed human baseline)...")
    samples: List[Dict[str, Any]] = []
    topics = [
        "machine learning natural language processing",
        "graph neural networks knowledge graph",
        "computational biology genomics",
        "distributed systems consensus algorithms",
    ]
    seen = set()
    for t_idx, q in enumerate(topics):
        res = requests.get(
            "https://api.openalex.org/works",
            params={
                "search": q,
                "filter": "publication_year:2016-2020,has_abstract:true,language:en",
                "per_page": 45,
                "select": "id,doi,title,publication_year,abstract_inverted_index,authorships",
            },
            headers={"User-Agent": "ResearcherGPT-Benchmark/1.0"},
            timeout=25,
        )
        if res.status_code == 200:
            for w_idx, work in enumerate(res.json().get("results", [])):
                wid = work.get("id") or f"oa_{t_idx}_{w_idx}"
                if wid in seen:
                    continue
                abs_text = reconstruct_openalex_abstract(work.get("abstract_inverted_index"))
                if len(abs_text.split()) >= 75:
                    seen.add(wid)
                    authors = [
                        (a.get("author") or {}).get("display_name", "")
                        for a in (work.get("authorships") or [])[:4]
                    ]
                    samples.append({
                        "doc_id": f"oa_pre2021_{t_idx}_{w_idx}",
                        "group_id": wid,
                        "dataset": "OpenAlex_Pre2021",
                        "domain": "academic_abstract",
                        "label": 0,
                        "generator": "human_pre2021",
                        "attack": "none",
                        "year": work.get("publication_year"),
                        "doi": work.get("doi") or "",
                        "title": work.get("title") or "",
                        "authors": [a for a in authors if a],
                        "text": abs_text.strip(),
                    })
    print(f"  -> {len(samples)} Pre-2021 OpenAlex human academic samples")
    return samples


def collect_paws() -> List[Dict[str, Any]]:
    print("[BenchData] Collecting PAWS paraphrase vs adversarial same-topic non-paraphrase test split...")
    rows = fetch_hf_rows("google-research-datasets/paws", "labeled_final", "test", offset=0, length=100)
    rows += fetch_hf_rows("google-research-datasets/paws", "labeled_final", "test", offset=100, length=100)
    pairs = []
    for r in rows:
        pairs.append({
            "id": r.get("id"),
            "sentence1": r.get("sentence1", ""),
            "sentence2": r.get("sentence2", ""),
            "label": int(r.get("label", 0)),
        })
    print(f"  -> {len(pairs)} PAWS test pairs")
    return pairs


def _patchwrite_sentence(sent: str, rng: random.Random) -> str:
    subs = {
        "show": "demonstrate",
        "shows": "demonstrates",
        "propose": "introduce",
        "proposed": "introduced",
        "method": "approach",
        "methods": "approaches",
        "results": "findings",
        "significant": "substantial",
        "performance": "effectiveness",
        "improve": "enhance",
        "improves": "enhances",
        "using": "utilizing",
        "based": "grounded",
        "analysis": "examination",
        "model": "framework",
        "models": "frameworks",
        "data": "information",
        "large": "extensive",
        "novel": "new",
    }
    words = sent.split()
    out = []
    for w in words:
        lw = w.lower().strip(".,;:")
        punct = w[len(lw):] if len(w) > len(lw) and w[:-1].lower() == lw else ""
        if lw in subs and rng.random() < 0.6:
            rep = subs[lw]
            if w[0].isupper():
                rep = rep.capitalize()
            out.append(rep + punct)
        else:
            out.append(w)
    return " ".join(out)


def build_plagiarism_benchmark(openalex_docs: List[Dict[str, Any]], paws_pairs: List[Dict[str, Any]]) -> Dict[str, Any]:
    """
    Constructs an offline verifiable academic plagiarism benchmark corpus + evaluation suite:
    - corpus_sources: real Pre-2021 OpenAlex abstracts + extracted PAWS source sentences
    - test_cases: labeled documents covering exact copy, patchwriting, uncited paraphrase,
      properly quoted text, properly attributed paraphrase, clean original writing, and
      same-vocabulary non-paraphrase negatives.
    """
    print("[BenchData] Building PAN-style Academic Plagiarism & Attribution Benchmark...")
    rng = random.Random(42)
    corpus_sources: List[Dict[str, Any]] = []
    for doc in openalex_docs[:60]:
        corpus_sources.append({
            "source_id": doc["doc_id"],
            "title": doc.get("title") or "Untitled Pre-2021 Work",
            "authors": doc.get("authors") or ["Unknown Author"],
            "year": doc.get("year") or 2019,
            "doi": doc.get("doi") or "",
            "text": doc["text"],
        })

    # Add true PAWS sources so paraphrase detector can be tested in full-doc retrieval too
    true_paws = [p for p in paws_pairs if p["label"] == 1][:25]
    false_paws = [p for p in paws_pairs if p["label"] == 0][:25]
    for p in true_paws:
        corpus_sources.append({
            "source_id": f"paws_pos_{p['id']}",
            "title": f"PAWS Reference Passage {p['id']}",
            "authors": ["Reference Author"],
            "year": 2018,
            "doi": "",
            "text": p["sentence1"],
        })

    filler_human = (
        "Experimental evaluation was conducted across held-out validation splits to verify generalization "
        "under controlled hyperparameter configurations. Across all runs, variance remained bounded and "
        "qualitative inspection confirmed coherent domain behavior."
    )

    test_cases: List[Dict[str, Any]] = []

    # 1. Direct copy-paste plagiarism (varying fractions)
    for idx in range(10):
        src = corpus_sources[idx]
        sents = [s.strip() for s in src["text"].split(". ") if len(s.split()) >= 10]
        if len(sents) < 2:
            continue
        copied = ". ".join(sents[:2]) + "."
        query = f"In recent literature, researchers investigate foundational challenges in scalable modeling. {copied} {filler_human}"
        test_cases.append({
            "case_id": f"plag_exact_{idx}",
            "category": "direct_plagiarism",
            "expected_plagiarism": True,
            "expected_exact_min_pct": 15.0,
            "expected_source_id": src["source_id"],
            "query_text": query,
            "references": [],
        })

    # 2. Patchwriting (unattributed synonym-substituted copying)
    for idx in range(10, 20):
        src = corpus_sources[idx]
        sents = [s.strip() for s in src["text"].split(". ") if len(s.split()) >= 10]
        if len(sents) < 2:
            continue
        patch = ". ".join(_patchwrite_sentence(s, rng) for s in sents[:2]) + "."
        query = f"Prior work examines domain adaptation under noisy constraints. {patch} {filler_human}"
        test_cases.append({
            "case_id": f"plag_patch_{idx}",
            "category": "patchwriting",
            "expected_plagiarism": True,
            "expected_exact_min_pct": 5.0,
            "expected_source_id": src["source_id"],
            "query_text": query,
            "references": [],
        })

    # 3. Unattributed Paraphrased Plagiarism (PAWS positive pairs embedded without citation)
    for idx, p in enumerate(true_paws[:10]):
        query = f"Historical records document critical milestones in institutional development. {p['sentence2']} {filler_human}"
        test_cases.append({
            "case_id": f"plag_paraphrase_{idx}",
            "category": "uncited_paraphrase",
            "expected_plagiarism": True,
            "expected_exact_min_pct": 0.0,
            "expected_source_id": f"paws_pos_{p['id']}",
            "query_text": query,
            "references": [],
        })

    # 4. Properly Quoted Material (MUST NOT count as unattributed plagiarism!)
    for idx in range(20, 30):
        src = corpus_sources[idx]
        sents = [s.strip() for s in src["text"].split(". ") if len(s.split()) >= 10]
        if not sents:
            continue
        author_last = (src["authors"][0].split()[-1] if src["authors"] else "Smith")
        quote = f'As noted by {author_last} ({src["year"]}), "{sents[0]}." [1]'
        query = f"This study builds carefully upon prior empirical observations. {quote} {filler_human}"
        test_cases.append({
            "case_id": f"fair_quote_{idx}",
            "category": "properly_quoted",
            "expected_plagiarism": False,
            "expected_exact_min_pct": 0.0,
            "expected_source_id": src["source_id"],
            "query_text": query,
            "references": [f"[1] {author_last}, \"{src['title']}\", {src['year']}."],
        })

    # 5. Clean / Independent + Standard Academic Method Boilerplate + PAWS Hard Negatives
    for idx in range(30, 40):
        src = corpus_sources[idx]
        fp = false_paws[idx - 30]
        boilerplate = "We evaluate our framework using standard cross-validation, precision, recall, and F1-score metrics."
        # Use non-overlapping clean OpenAlex document held out (idx >= 70)
        heldout = openalex_docs[min(len(openalex_docs) - 1, 40 + idx)]
        query = f"{heldout['text']} {boilerplate} {fp['sentence2']}"
        test_cases.append({
            "case_id": f"clean_neg_{idx}",
            "category": "clean_or_hard_negative",
            "expected_plagiarism": False,
            "expected_exact_min_pct": 0.0,
            "expected_source_id": None,
            "query_text": query,
            "references": [],
        })

    print(f"  -> {len(corpus_sources)} corpus sources, {len(test_cases)} labeled plagiarism test cases")
    return {"corpus_sources": corpus_sources, "test_cases": test_cases}


if __name__ == "__main__":
    ai_path = OUT_DIR / "ai_detection_benchmark.json"
    paws_path = OUT_DIR / "paws_paraphrase_test.json"

    existing = json.loads(ai_path.read_text(encoding="utf-8")) if ai_path.exists() else []
    by_doc_id = {d["doc_id"]: d for d in existing}

    hc3_existing = [d for d in existing if d.get("dataset") == "HC3"]
    openalex_existing = [d for d in existing if d.get("dataset") == "OpenAlex_Pre2021"]

    hc3 = hc3_existing if len(hc3_existing) >= 400 else collect_hc3()
    openalex = openalex_existing if len(openalex_existing) >= 140 else collect_pre2021_openalex()
    raid = collect_raid_abstracts()
    dmitva = collect_dmitva_essays()

    for doc in hc3 + openalex + raid + dmitva:
        by_doc_id[doc["doc_id"]] = doc

    ai_samples = list(by_doc_id.values())
    ai_path.write_text(json.dumps(ai_samples, indent=2), encoding="utf-8")

    if paws_path.exists():
        paws_pairs = json.loads(paws_path.read_text(encoding="utf-8"))
        print(f"[BenchData] Reusing {len(paws_pairs)} cached PAWS test pairs")
    else:
        paws_pairs = collect_paws()
        paws_path.write_text(json.dumps(paws_pairs, indent=2), encoding="utf-8")

    plag_suite = build_plagiarism_benchmark(openalex, paws_pairs)
    plag_path = OUT_DIR / "plagiarism_benchmark.json"
    plag_path.write_text(json.dumps(plag_suite, indent=2), encoding="utf-8")

    print(f"Saved {len(ai_samples)} AI benchmark docs -> {ai_path}")
    print(f"Saved {len(paws_pairs)} PAWS paraphrase pairs -> {paws_path}")
    print(f"Saved {len(plag_suite['test_cases'])} plagiarism cases -> {plag_path}")
