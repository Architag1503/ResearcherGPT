"""
Downloads and locally caches candidate neural AI detectors, causal LM perplexity/curvature
models, and cross-encoder paraphrase verification models from HuggingFace Hub so all
subsequent benchmarking runs offline and deterministically.
"""
from transformers import (
    AutoTokenizer,
    AutoModelForSequenceClassification,
    AutoModelForCausalLM,
)

CLASSIFIER_CANDIDATES = [
    "Hello-SimpleAI/chatgpt-detector-roberta",
    "fakespot-ai/roberta-base-ai-text-detection-v1",
    "openai-community/roberta-base-openai-detector",
    "cross-encoder/stsb-distilroberta-base",
    "cross-encoder/nli-deberta-v3-small",
]

CAUSAL_LM_CANDIDATES = [
    "distilgpt2",
]

if __name__ == "__main__":
    for name in CLASSIFIER_CANDIDATES:
        print(f"[Cache] Downloading sequence model: {name}")
        AutoTokenizer.from_pretrained(name)
        AutoModelForSequenceClassification.from_pretrained(name)
        print(f"  -> OK: {name}")

    for name in CAUSAL_LM_CANDIDATES:
        print(f"[Cache] Downloading causal LM: {name}")
        AutoTokenizer.from_pretrained(name)
        AutoModelForCausalLM.from_pretrained(name)
        print(f"  -> OK: {name}")

    print("All candidate models cached locally.")
