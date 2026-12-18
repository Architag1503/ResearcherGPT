# ResearcherGPT — Academic Integrity Intelligence Engine (v2)

## 1. Overview

ResearcherGPT separates **AI-Generated Content Detection (Engine A)** and **Academic Plagiarism & Source Attribution (Engine B)** into two independently evaluated, modular Python forensic engines exposed via FastAPI (`POST /api/integrity/analyze`), invoked asynchronously by Express (`server/src/controllers/plagiarism.controller.ts`), persisted with additive provenance fields in MongoDB (`server/src/models/PlagiarismReport.ts`), and rendered distinctly in the Next.js workspace (`client/src/app/projects/[projectId]/page.tsx` and `client/src/app/plagiarism/page.tsx`). A hardened TypeScript lexical/deduplicated fallback (`server/src/utils/plagiarismEngine.ts`) preserves backwards compatibility when the Python service is unavailable and explicitly abstains from AI judgment in degraded fallback mode.

---

## 2. Stage 1 Audit & Root Causes of Prior Turnitin Discrepancy

Audit of the legacy pipeline (`server/src/utils/plagiarismEngine.ts`, lines 210–1284) isolated four structural causes of disagreement against Turnitin and academic ground truth:

1. **Unigram Entropy Labeled as "Perplexity" & Uncalibrated AI Rules (`detectAIContent`)**:
   - Computed $2^{H}$ over raw word frequencies (unused in `aiProbability`) rather than causal next-token conditional probability.
   - Penalized long human scholarly papers via raw Type-Token Ratio (`vocabRichness < 0.30` $\rightarrow$ `+15`) and double-counted `burstiness` (`+10`) plus 13 flat `+5..+25` formal-connective bonuses.
   - **Empirical Consequence**: On `n = 1,073` benchmark documents (`HC3`, `RAID`, `Dmitva_Essays`, `OpenAlex_Pre2021`), the legacy TypeScript AI detector achieved **ROC-AUC = `0.5517`, Recall = `0.0018`, F1 = `0.0036`, Brier = `0.3875`, ECE = `0.3599`**, producing `mean_p = 0.113–0.187` regardless of human vs LLM authorship.
2. **Diluted & Double-Counted Plagiarism Weights (`runPlagiarismDetection`)**:
   - Combined `0.35*exact + 0.40*semantic + 0.10*citation + 0.05*structure + 0.05*formula + 0.03*figure + 0.02*code`.
   - Counted matching bibliography entries (`citationScore`) and IMRaD headings (`structureScore`) as plagiarism, diluted true verbatim copy-paste coverage by `0.35`, and iterated `[...exactMatches, ...semanticMatches]` twice when counting matched sentences per source.
3. **Sparse Unigram TF-IDF Confusion on Paraphrases (`detectSemanticPlagiarism`)**:
   - Treated sparse unigram TF-IDF cosine `> 0.70` as "semantic plagiarism", yielding **Precision = `0.3950`, Accuracy = `0.3950`, Recall = `1.0000`, ROC-AUC = `0.4578`** on `google-research-datasets/paws` (flagging 100% of adversarial word-reordered non-paraphrases).
4. **HTML/Quotation/Abbreviation Blindness & Narrow Retrieval (`parseDocument`, `discoverSources`)**:
   - Did not strip HTML tags (`<p>`, `<div>`, `<table>`) or `References` tails; split on `et al.` / `Fig. 1.`; never isolated quotation marks `"..."`; and queried only OpenAlex with title + 4 longest sentences.
   - On the 50-case plagiarism attribution benchmark, legacy TS flagged **90% (`0.90`) of properly quoted citations** with `12.20%` average overall score.

---

## 3. Architecture

```mermaid
flowchart TD
    D["Manuscript Sections & References"] --> P["AcademicDocumentCleaner (HTML, LaTeX, Bib, Quotes, Inline Citations)"]
    P -->|"Clean Prose"| EA["Engine A: Hybrid AI Detector"]
    P -->|"Non-Quoted, Non-Boilerplate Sentences"| EB["Engine B: Academic Plagiarism Detector"]
    EA --> EA1["Neural Encoders: Hello-SimpleAI + Fakespot RoBERTa"]
    EA --> EA2["LM Statistical Forensics (distilgpt2): Fast-DetectGPT Curvature + GLTR + Entropy"]
    EA --> EA3["Length-Invariant Stylometry: MTLD, Yule's K, Burstiness, Discourse Rate"]
    EA1 & EA2 & EA3 --> CAL["GroupKFold Logistic Calibration (ai_calibration_v1.json) + Abstention Gate"]
    EB --> EB1["Layer 1: 5-Shingle Winnowing + Contiguous/LCS Token Spans"]
    EB --> EB2["Layer 2: OpenAlex + Crossref + Semantic Scholar + arXiv + Local Corpus"]
    EB --> EB3["Layer 3: Bi-Encoder (MiniLM-L6-v2) -> Bidirectional NLI (nli-deberta-v3-small)"]
    EB1 & EB2 & EB3 --> MERGE["Disjoint Per-Sentence Token Interval Merger (Zero Double Counting)"]
    CAL & MERGE --> RPT["Separated UI & Additive PlagiarismReport Schema"]
```

---

## 4. Mathematical Formulations

### 4.1 Analytical Fast-DetectGPT Conditional Curvature (`ai-service/detection/lm_statistical.py`)
For causal language model $P_\theta$ (default `distilgpt2`, up to `896` tokens across `448`-token windows with `384`-token stride), at target token $x_t$ given prefix $x_{<t}$:

$$\mu_t = \sum_{v \in \mathcal{V}} P_\theta(v \mid x_{<t}) \log P_\theta(v \mid x_{<t}), \qquad \sigma_t^2 = \sum_{v \in \mathcal{V}} P_\theta(v \mid x_{<t}) \left(\log P_\theta(v \mid x_{<t}) - \mu_t\right)^2$$

$$d_{\text{curvature}} = \frac{\sum_{t=1}^{T} \left(\log P_\theta(x_t \mid x_{<t}) - \mu_t\right)}{\sqrt{\sum_{t=1}^{T} \sigma_t^2 + \epsilon}}$$

GLTR exact rank fractions quantify the proportion of tokens with rank $< 10$, $[10, 100)$, $[100, 1000)$, and $\ge 1000$ under $P_\theta(\cdot \mid x_{<t})$.

### 4.2 Bidirectional NLI Paraphrase Verification (`ai-service/detection/plagiarism_detector.py`)
Let `all-MiniLM-L6-v2` cosine similarity retrieve candidate pairs $(\cos(e_q, e_s) \ge 0.65)$. A pair $(q, s)$ is verified as paraphrased equivalence only if mutual entailment under `cross-encoder/nli-deberta-v3-small` clears threshold $\tau_{\text{nli}} = 0.80$:

$$S_{\text{para}}(q, s) = \min\Big(P_{\text{NLI}}(\text{entail} \mid q \rightarrow s),\; P_{\text{NLI}}(\text{entail} \mid s \rightarrow q)\Big)$$

### 4.3 Non-Overlapping Token Coverage Aggregation
Within each sentence $q_i$ of length $L_i$ tokens, matched intervals are merged cleanly (`_merge_intervals`) and claimed sequentially without replacement in exclusivity order:
`direct_plagiarism` $\succ$ `patchwriting` $\succ$ `uncited_paraphrase` $\succ$ `properly_quoted` $\succ$ `cited_paraphrase`:

$$\text{Unattributed Plagiarism \%} = \frac{\sum_i \left|I_{\text{direct}}(i) \cup I_{\text{patch}}(i) \cup I_{\text{uncited\_para}}(i)\right|}{\sum_i L_i} \times 100$$

### 4.4 Calibrated Document Probability vs AI Coverage (`ai-service/detection/ai_detector.py`)
- **Document Likelihood $\hat{p}_{\text{doc}}$**: $\sigma\big(\beta_0 + \sum_k w_k \frac{f_k - \mu_k}{s_k}\big)$ over neural logits (`Hello-SimpleAI/chatgpt-detector-roberta`, `fakespot-ai/roberta-base-ai-text-detection-v1`), `distilgpt2` statistical features, and length-invariant stylometric features (`MTLD`, `Yule's K`, `sent_len_cv`). Fitted on `GroupKFold(n_splits=5)` grouped by `group_id` (`ai_calibration_v1.json`).
- **Token-Weighted AI Coverage %**: $\frac{\sum_j w_j \cdot \mathbb{I}(\hat{p}_j \ge 0.55)}{\sum_j w_j} \times 100$ across paragraph windows $j$ of word count $w_j$.
- **Abstention & Uncertainty**: Automatically abstains when body word count $< 120$ or non-ASCII script ratio $> 0.12$; reports analytical uncertainty from inter-model standard deviation, token count reliability, and boundary margin.

---

## 5. Observed Benchmark & Ablation Results

### 5.1 AI Detection (`n = 1,073` documents, 5-Fold `GroupKFold` Out-Of-Fold)

| Model / Ablation | Acc | Prec | Rec | F1 | ROC-AUC | PR-AUC | FPR | FNR | Brier | ECE | ms/doc |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| `Legacy_TS_Baseline` | 0.4837 | 1.0000 | 0.0018 | 0.0036 | 0.5517 | 0.5384 | 0.0000 | 0.9982 | 0.3875 | 0.3599 | 0.2 |
| `Stylometry_Only_OOF` | 0.7661 | 0.7630 | 0.7946 | 0.7785 | 0.8222 | 0.8220 | 0.2645 | 0.2054 | 0.1733 | 0.0621 | 3.4 |
| `Statistical_LM_Curvature_GLTR_OOF` | 0.8639 | 0.8822 | 0.8505 | 0.8661 | 0.9363 | 0.9499 | 0.1216 | 0.1495 | 0.0989 | 0.0220 | 309.1 |
| `Neural_HelloSimpleAI_Raw` | 0.8043 | 0.9700 | 0.6414 | 0.7722 | 0.9182 | 0.9361 | 0.0212 | 0.3586 | 0.1729 | 0.1741 | 272.1 |
| `Neural_Fakespot_Raw` | 0.9049 | 0.8578 | 0.9784 | 0.9141 | 0.9884 | 0.9905 | 0.1737 | 0.0216 | 0.0770 | 0.0894 | 262.6 |
| `Neural_OpenAI_RoBERTa_Raw` | 0.7922 | 0.9192 | 0.6559 | 0.7655 | 0.8318 | 0.8838 | 0.0618 | 0.3441 | 0.1891 | 0.1739 | 262.9 |
| `Neural_2Model_Stack_OOF` | 0.9525 | 0.9599 | 0.9477 | 0.9538 | 0.9901 | 0.9918 | 0.0425 | 0.0523 | 0.0368 | 0.0275 | 534.7 |
| `Neural_Plus_LM_Curvature_OOF` | 0.9590 | 0.9637 | 0.9568 | 0.9602 | 0.9945 | 0.9953 | 0.0386 | 0.0432 | 0.0286 | 0.0262 | 843.8 |
| **`Full_Hybrid_Stack_OOF` (Selected)** | **0.9664** | **0.9710** | **0.9640** | **0.9675** | **0.9955** | **0.9961** | **0.0309** | **0.0360** | **0.0250** | **0.0220** | **847.2** |

### 5.2 Plagiarism & Paraphrase Discrimination

- **PAWS Adversarial Non-Paraphrase Benchmark (`n = 200` test pairs)**:
  - `Legacy_TS_TFIDF_Baseline`: Acc `0.3950`, Prec `0.3950`, Rec `1.0000`, F1 `0.5663`, ROC-AUC `0.4578`
  - `all-MiniLM-L6-v2` (thr `0.93`): Acc `0.4400`, F1 `0.5692`, ROC-AUC `0.6203`
  - `cross-encoder/stsb-distilroberta-base` (thr `0.90`): Acc `0.4500`, F1 `0.5833`, ROC-AUC `0.5832`
  - **`cross-encoder/nli-deberta-v3-small` Bidirectional Entailment (thr `0.85`)**: Acc **`0.7350`**, Prec **`0.6121`**, Rec **`0.8987`**, F1 **`0.7282`**, ROC-AUC **`0.8098`**
- **Controlled 50-Case Plagiarism & Attribution Suite**:
  - `Legacy TS`: Acc `0.8000`, Prec `0.7500`, Rec `1.0000`, F1 `0.8571` (`90%` false-positive rate on `properly_quoted`)
  - **`Engine B v2`**: Acc **`0.9800`**, Prec **`0.9677`**, Rec **`1.0000`**, F1 **`0.9836`**, Source `Precision@1 = 1.0000`, `MRR = 1.0000`, `nDCG@5 = 1.0000` (`0.00%` unattributed plagiarism on `properly_quoted`, cleanly isolating `35.48%` quoted overlap).

---

## 6. Turnitin Comparative Analysis & Limitations

- **Methodological Reasons for Score Discrepancy**:
  1. Turnitin suppresses AI estimates between `1%–19%` (`*` asterik band), excludes short sentences, and runs proprietary sliding-window classifiers trained on Turnitin's commercial student/publisher archive; ResearcherGPT reports calibrated probabilities, token-weighted coverage, 95% confidence bounds, and explicit inter-model disagreement (`< 120` words or non-English inputs abstain).
  2. For similarity, proprietary suites index closed-access paywalled publisher corpora (Elsevier, Springer, IEEE Xplore full text), whereas ResearcherGPT searches local uploaded project PDFs plus open-access abstracts/metadata via OpenAlex, Crossref, Semantic Scholar, and arXiv.
  3. Controlled 8-category validation (`ai-service/benchmarks/turnitin_comparison.py`) supports pairing user-supplied Turnitin reports (`--turnitin-reports`) to compute MAE, MSE, Spearman $\rho$, and disagreement without fabricating proprietary scores.
- **Known Generator Limitation**: On `RAID` abstracts, `Full_Hybrid_Stack_OOF` achieved `>= 96.9%` recall on `gpt4`, `chatgpt`, `gpt3`, `llama-chat`, and `mistral-chat`, and `73.3%` recall on `cohere` (`mean_prob = 0.6933`). Non-English manuscripts trigger automatic fairness abstention until dedicated multilingual detectors are benchmarked.
