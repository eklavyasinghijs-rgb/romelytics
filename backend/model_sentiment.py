"""Multilingual sentiment model wrapper (ONNX, CPU).

Model: Horizon-Labs/multilingual-sentiment-small
  - Apache-2.0, ModernBERT sequence classifier
  - labels: negative / neutral / positive
  - languages: en, de, fr, es, pt, it, and more

polarity = P(positive) - P(negative), in [-1, 1].

Speed on CPU (AMD Ryzen 5 7520U, 4 cores / 8 threads), measured on real reviews:
  - torch: about 4 reviews/s
  - ONNX quantized: about 19 reviews/s with 4 sessions x 2 threads and batches
    sorted by text length
  - appended '<br>' translations are cut before scoring (about 30% shorter input)

Two-pass scoring (same result as the 128-token pass, about 1.5x faster on CPU):
  - pass 1: reviews with 64 tokens or less, with a 64-token limit (about 79%)
  - pass 2: longer reviews only, with the full 128-token limit
  A short review gets the same tokens in both passes, so the result is the same.
  Set ML_MODEL_FAST_LEN=128 to turn this off.
"""
import json
import os
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache

import numpy as np
import onnxruntime as ort
from huggingface_hub import hf_hub_download
from transformers import AutoTokenizer

MODEL_REPO = "Horizon-Labs/multilingual-sentiment-small"
ONNX_FILE = "onnx/model_quantized.onnx"
BATCH_SIZE = 32
MAX_LEN = int(os.environ.get("ML_MODEL_MAX_LEN", "128"))
FAST_LEN = int(os.environ.get("ML_MODEL_FAST_LEN", "64"))
DEFAULT_SESSIONS = int(os.environ.get("ML_MODEL_SESSIONS", "4"))
DEFAULT_THREADS = int(os.environ.get("ML_MODEL_THREADS", "2"))


def cut_translation(text):
    """Drop an appended machine translation after '<br>' (same rule as lead_text).

    Inside Airbnb adds '<br/><br/>' + translated text to many reviews. The first
    part is the original review. Cutting the translation makes the model input
    about 30% shorter with no loss of meaning.
    """
    if not text:
        return ""
    cut = text.lower().find("<br")
    if cut > 0:
        head = text[:cut].strip()
        if len(head) >= 30:
            return head
    return text


class ModelSentiment:
    def __init__(self, sessions=None, threads=None):
        self.tokenizer = AutoTokenizer.from_pretrained(MODEL_REPO)
        with open(hf_hub_download(MODEL_REPO, "config.json"), "r", encoding="utf-8") as fh:
            cfg = json.load(fh)
        id2label = cfg.get("id2label") or {
            str(i): l for i, l in enumerate(("negative", "neutral", "positive"))
        }
        self.labels = [id2label[str(i)] for i in range(len(id2label))]
        self._neg = self.labels.index("negative")
        self._pos = self.labels.index("positive")

        self.threads = int(threads or DEFAULT_THREADS)
        self.n_sessions = max(1, int(sessions or DEFAULT_SESSIONS))
        path = hf_hub_download(MODEL_REPO, ONNX_FILE)
        self.sessions = [self._make_session(path) for _ in range(self.n_sessions)]

    def _make_session(self, path):
        so = ort.SessionOptions()
        so.intra_op_num_threads = self.threads
        so.inter_op_num_threads = int(os.environ.get("ML_MODEL_INTER", "1"))
        so.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_ALL
        return ort.InferenceSession(path, so, providers=["CPUExecutionProvider"])

    def _run(self, session, cut, indices, max_len):
        """Score cut texts at `indices` (already sorted by length) with one session."""
        out = {}
        for start in range(0, len(indices), BATCH_SIZE):
            sub = indices[start:start + BATCH_SIZE]
            batch = [cut[i] for i in sub]
            enc = self.tokenizer(
                batch, truncation=True, max_length=max_len, padding=True, return_tensors="np"
            )
            feeds = {k: v.astype(np.int64) for k, v in enc.items()}
            logits = session.run(["logits"], feeds)[0].astype(np.float64)
            logits -= logits.max(axis=1, keepdims=True)
            probs = np.exp(logits)
            probs /= probs.sum(axis=1, keepdims=True)
            polarity = probs[:, self._pos] - probs[:, self._neg]
            for j, i in enumerate(sub):
                out[i] = (self.labels[int(probs[j].argmax())], float(polarity[j]))
        return out

    def _pass(self, cut, indices, max_len):
        """Score indices (sorted by length) across sessions. Returns {index: result}."""
        if not indices:
            return {}
        parts = min(self.n_sessions, max(1, len(indices) // 64))
        if parts == 1:
            return self._run(self.sessions[0], cut, indices, max_len)
        size = (len(indices) + parts - 1) // parts
        chunks = [indices[i:i + size] for i in range(0, len(indices), size)]
        found = {}
        with ThreadPoolExecutor(max_workers=len(chunks)) as ex:
            futs = [
                ex.submit(self._run, self.sessions[j], cut, chunk, max_len)
                for j, chunk in enumerate(chunks)
            ]
            for fut in futs:
                found.update(fut.result())
        return found

    def score_batch(self, texts):
        """Score a list of texts. Returns a list of (label, polarity) in input order."""
        n = len(texts)
        results = [None] * n
        if n == 0:
            return results
        cut = [cut_translation(t or "")[:4000] for t in texts]
        lens = [
            len(ids) for ids in self.tokenizer(
                cut, truncation=True, max_length=MAX_LEN, padding=False
            )["input_ids"]
        ]
        if FAST_LEN < MAX_LEN:
            short = sorted((i for i in range(n) if lens[i] <= FAST_LEN), key=lambda i: lens[i])
            long_ = sorted((i for i in range(n) if lens[i] > FAST_LEN), key=lambda i: lens[i])
        else:
            short, long_ = [], sorted(range(n), key=lambda i: lens[i])
        found = self._pass(cut, short, min(FAST_LEN, MAX_LEN))
        found.update(self._pass(cut, long_, MAX_LEN))
        for i, value in found.items():
            results[i] = value
        return results

    def score_one(self, text):
        return self.score_batch([text])[0]


@lru_cache(maxsize=1)
def get_model():
    return ModelSentiment()
