"""
ResearcherGPT Academic Integrity Detection Package.

Engine A: Hybrid AI-Generated Content Detection (Statistical LM Curvature + GLTR +
          Neural Transformer Classifier + Length-Invariant Stylometry + Calibration & Abstention)
Engine B: Academic Plagiarism & Source Attribution Detection (Quote/Citation/Bib Firewall +
          Exact Shingle/LCS Alignment + Bi-Encoder Retrieval + Cross-Encoder Paraphrase Verification +
          Interval-Merged Zero-Double-Counting Coverage)
"""
import os

# Enforce PyTorch backend in transformers/sentence-transformers so TensorFlow (~/.keras) is never loaded
os.environ.setdefault("USE_TF", "0")
os.environ.setdefault("USE_TORCH", "1")
os.environ.setdefault("TRANSFORMERS_NO_TF", "1")
os.environ.setdefault("TOKENIZERS_PARALLELISM", "false")
