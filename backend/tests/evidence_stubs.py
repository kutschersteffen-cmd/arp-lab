"""Offline stand-ins for the two models the evidence index needs, so no test downloads MiniLM or its tokenizer."""

from __future__ import annotations

import re
import zlib
from types import SimpleNamespace

import numpy as np


class WordTokenizer:
    """One token per word, plus [CLS] and [SEP] without offsets, like the real tokenizer's output shape."""

    def encode(self, text: str):
        words = list(re.finditer(r"\S+", text))
        return SimpleNamespace(ids=[0] * (len(words) + 2), offsets=[(0, 0), *(m.span() for m in words), (0, 0)])


class BagOfWordsEmbedder:
    """Stands in for fastembed's MiniLM: unit vectors from hashed words, so texts that share words are close."""

    def embed(self, texts):
        out = np.zeros((len(texts), 384), dtype=np.float32)
        for i, text in enumerate(texts):
            for word in re.findall(r"[^\W_]+", text.lower()):
                out[i, zlib.crc32(word.encode()) % 384] += 1.0
        norms = np.linalg.norm(out, axis=1, keepdims=True)
        return list(out / np.where(norms == 0, 1.0, norms))
