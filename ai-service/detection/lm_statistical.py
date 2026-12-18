"""
Statistical Language Model Forensic Analyzer (Engine A — Layer 1).

Computes exact next-token conditional distributions from a local causal language
model (default `distilgpt2` for CPU efficiency) in a single forward pass per chunk:
1. True causal perplexity & mean log-probability (not fake unigram word frequency).
2. Token-level Shannon entropy & surprisal variance.
3. GLTR Rank Histogram fractions (Top-10, Top-100, Top-1000, >1000; Gehrmann et al., 2019).
4. Analytical Fast-DetectGPT conditional probability curvature (Bao et al., ICLR 2024):
   d = sum_t (log P(x_t|x_<t) - E[log P(.|x_<t)]) / sqrt(sum_t Var[log P(.|x_<t)]).
"""
from __future__ import annotations

import logging
import math
from functools import lru_cache
from typing import Dict, Tuple

import torch
import torch.nn.functional as F
from transformers import AutoModelForCausalLM, AutoTokenizer

logger = logging.getLogger(__name__)


@lru_cache(maxsize=2)
def _load_causal_lm(model_name: str = "distilgpt2") -> Tuple[AutoTokenizer, AutoModelForCausalLM]:
    try:
        tokenizer = AutoTokenizer.from_pretrained(model_name, local_files_only=True)
        model = AutoModelForCausalLM.from_pretrained(model_name, local_files_only=True)
    except Exception:
        tokenizer = AutoTokenizer.from_pretrained(model_name, local_files_only=False)
        model = AutoModelForCausalLM.from_pretrained(model_name, local_files_only=False)
    model.eval()
    return tokenizer, model


class LMStatisticalAnalyzer:
    """Computes GLTR, Perplexity, Entropy, and Analytical Fast-DetectGPT Curvature."""

    def __init__(self, model_name: str = "distilgpt2", max_chunk_tokens: int = 448, stride: int = 384):
        self.model_name = model_name
        self.max_chunk_tokens = max_chunk_tokens
        self.stride = stride
        self._tokenizer = None
        self._model = None

    def _ensure_loaded(self) -> None:
        if self._model is None or self._tokenizer is None:
            self._tokenizer, self._model = _load_causal_lm(self.model_name)

    def analyze(self, text: str) -> Dict[str, float]:
        self._ensure_loaded()
        assert self._tokenizer is not None and self._model is not None

        if not text or len(text.split()) < 15:
            return {
                "token_count": 0.0,
                "lm_perplexity": 0.0,
                "mean_log_prob": -10.0,
                "mean_token_entropy": 0.0,
                "surprisal_std": 0.0,
                "gltr_top10": 0.0,
                "gltr_top100": 0.0,
                "gltr_top1000": 0.0,
                "gltr_tail": 0.0,
                "mean_log_rank": 0.0,
                "fast_detect_curvature": 0.0,
            }

        # Cap input length to ~896 tokens (2 chunks of 448) and pre-trim characters cleanly
        enc = self._tokenizer(text[:5500], return_tensors="pt", truncation=True, max_length=896)
        input_ids = enc["input_ids"][0]
        seq_len = int(input_ids.size(0))
        if seq_len < 12:
            return {
                "token_count": float(seq_len),
                "lm_perplexity": 0.0,
                "mean_log_prob": -10.0,
                "mean_token_entropy": 0.0,
                "surprisal_std": 0.0,
                "gltr_top10": 0.0,
                "gltr_top100": 0.0,
                "gltr_top1000": 0.0,
                "gltr_tail": 0.0,
                "mean_log_rank": 0.0,
                "fast_detect_curvature": 0.0,
            }

        all_log_probs = []
        all_entropies = []
        all_mu = []
        all_var = []
        all_ranks = []

        prev_end = 0
        with torch.no_grad():
            for begin in range(0, seq_len, self.stride):
                end = min(begin + self.max_chunk_tokens, seq_len)
                trg_len = end - prev_end
                if trg_len <= 1:
                    break
                chunk_ids = input_ids[begin:end].unsqueeze(0)
                logits = self._model(chunk_ids).logits[0]  # [L, V]

                # Position i predicts token i+1
                # We only score positions predicting tokens [prev_end .. end-1]
                start_pred = max(0, (prev_end - begin) - 1)
                if begin == 0:
                    start_pred = 0
                    target_ids = chunk_ids[0, 1:]
                    pred_logits = logits[:-1, :]
                else:
                    offset_in_chunk = prev_end - begin
                    target_ids = chunk_ids[0, offset_in_chunk:]
                    pred_logits = logits[offset_in_chunk - 1 : -1, :]

                if target_ids.numel() == 0:
                    prev_end = end
                    if end == seq_len:
                        break
                    continue

                log_probs = F.log_softmax(pred_logits, dim=-1)  # [T, V]
                probs = log_probs.exp()

                # Actual token log-prob log P(x_t | x_<t)
                token_lp = log_probs.gather(-1, target_ids.unsqueeze(-1)).squeeze(-1)

                # Exact analytical expectation mu_t = sum_v P(v) log P(v) = -Entropy_t
                mu_t = (probs * log_probs).sum(dim=-1)
                entropy_t = -mu_t
                # Analytical variance Var_t = E[(log P)^2] - mu_t^2
                second_moment = (probs * (log_probs * log_probs)).sum(dim=-1)
                var_t = torch.clamp(second_moment - mu_t * mu_t, min=1e-6)

                # Exact GLTR token rank (number of vocab items strictly more likely than target)
                target_logits = pred_logits.gather(-1, target_ids.unsqueeze(-1))
                ranks = (pred_logits > target_logits).sum(dim=-1)  # 0-indexed rank

                all_log_probs.append(token_lp)
                all_entropies.append(entropy_t)
                all_mu.append(mu_t)
                all_var.append(var_t)
                all_ranks.append(ranks)

                prev_end = end
                if end == seq_len:
                    break

        lp_cat = torch.cat(all_log_probs)
        ent_cat = torch.cat(all_entropies)
        mu_cat = torch.cat(all_mu)
        var_cat = torch.cat(all_var)
        rank_cat = torch.cat(all_ranks).float()

        n_eval = max(1, int(lp_cat.numel()))
        mean_lp = float(lp_cat.mean().item())
        ppl = math.exp(min(20.0, -mean_lp))
        mean_ent = float(ent_cat.mean().item())
        surprisal_std = float((-lp_cat).std(unbiased=False).item()) if n_eval > 1 else 0.0

        gltr_top10 = float((rank_cat < 10).float().mean().item())
        gltr_top100 = float(((rank_cat >= 10) & (rank_cat < 100)).float().mean().item())
        gltr_top1000 = float(((rank_cat >= 100) & (rank_cat < 1000)).float().mean().item())
        gltr_tail = float((rank_cat >= 1000).float().mean().item())
        mean_log_rank = float(torch.log1p(rank_cat).mean().item())

        discrepancy_num = float((lp_cat - mu_cat).sum().item())
        discrepancy_den = math.sqrt(float(var_cat.sum().item()) + 1e-8)
        curvature = discrepancy_num / discrepancy_den

        return {
            "token_count": float(n_eval),
            "lm_perplexity": round(ppl, 4),
            "mean_log_prob": round(mean_lp, 4),
            "mean_token_entropy": round(mean_ent, 4),
            "surprisal_std": round(surprisal_std, 4),
            "gltr_top10": round(gltr_top10, 4),
            "gltr_top100": round(gltr_top100, 4),
            "gltr_top1000": round(gltr_top1000, 4),
            "gltr_tail": round(gltr_tail, 4),
            "mean_log_rank": round(mean_log_rank, 4),
            "fast_detect_curvature": round(curvature, 4),
        }
