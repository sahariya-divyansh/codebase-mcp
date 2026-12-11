"""Embedding and reranking backends. Everything runs locally; nothing needs an API key.

* ``FastEmbedEmbedder``: ONNX models via fastembed (default ``jina-embeddings-v2-base-code``,
  trained on code/docstring pairs). Downloaded once, then fully offline.
* ``HashingEmbedder``: dependency-free fallback using signed feature hashing over code-aware
  sub-tokens. Weaker than a neural model but deterministic, instant, and useful in CI and on
  machines where downloading a model is not an option.
"""

from __future__ import annotations

import hashlib
import itertools
import logging
import math
from collections import Counter
from collections.abc import Sequence
from typing import Protocol

import numpy as np

from repomind.config import Settings
from repomind.text import STOPWORDS, split_identifier

log = logging.getLogger(__name__)


class Embedder(Protocol):
    name: str

    def embed_documents(self, texts: Sequence[str]) -> np.ndarray: ...

    def embed_query(self, text: str) -> np.ndarray: ...


class Reranker(Protocol):
    name: str

    def score(self, query: str, documents: Sequence[str]) -> list[float]: ...


class HashingEmbedder:
    def __init__(self, dim: int = 1024) -> None:
        self.dim = dim
        self.name = f"hashing-{dim}"

    def _features(self, text: str) -> Counter[str]:
        feats: Counter[str] = Counter()
        tokens: list[str] = []
        for raw in text.replace(".", " ").split():
            for part in split_identifier(
                "".join(ch if ch.isalnum() or ch == "_" else " " for ch in raw)
            ):
                if part not in STOPWORDS and len(part) > 1:
                    tokens.append(part)
        feats.update(tokens)
        feats.update(f"{a}_{b}" for a, b in itertools.pairwise(tokens))
        return feats

    def _vector(self, text: str) -> np.ndarray:
        vec = np.zeros(self.dim, dtype=np.float32)
        for feat, count in self._features(text).items():
            digest = hashlib.blake2b(feat.encode(), digest_size=8).digest()
            idx = int.from_bytes(digest[:4], "little") % self.dim
            sign = 1.0 if digest[4] & 1 else -1.0
            vec[idx] += sign * (1.0 + math.log(count))
        norm = np.linalg.norm(vec)
        return vec / norm if norm else vec

    def embed_documents(self, texts: Sequence[str]) -> np.ndarray:
        return (
            np.vstack([self._vector(t) for t in texts])
            if texts
            else np.zeros((0, self.dim), np.float32)
        )

    def embed_query(self, text: str) -> np.ndarray:
        return self._vector(text)


class FastEmbedEmbedder:
    def __init__(self, model: str, batch_size: int = 32) -> None:
        from fastembed import TextEmbedding

        self.name = model
        self._model = TextEmbedding(model_name=model)
        self._batch = batch_size

    def embed_documents(self, texts: Sequence[str]) -> np.ndarray:
        vecs = list(self._model.passage_embed(list(texts), batch_size=self._batch))
        return np.vstack(vecs).astype(np.float32) if vecs else np.zeros((0, 0), np.float32)

    def embed_query(self, text: str) -> np.ndarray:
        return np.asarray(next(iter(self._model.query_embed([text]))), dtype=np.float32)


class FastEmbedReranker:
    def __init__(self, model: str) -> None:
        from fastembed.rerank.cross_encoder import TextCrossEncoder

        self.name = model
        self._model = TextCrossEncoder(model_name=model)

    def score(self, query: str, documents: Sequence[str]) -> list[float]:
        return [float(s) for s in self._model.rerank(query, list(documents))]


def load_embedder(settings: Settings, indexed_with: str | None = None) -> Embedder:
    """Pick the embedder. In "auto" mode an existing index wins: queries must be embedded by
    the same model as the chunks, or cosine similarity is meaningless."""
    choice = settings.embedder.lower()
    if choice == "auto" and indexed_with:
        if indexed_with.startswith("hashing-"):
            return HashingEmbedder(int(indexed_with.split("-", 1)[1]))
        return FastEmbedEmbedder(indexed_with)
    if choice == "hashing":
        return HashingEmbedder()
    if choice in ("auto", "fastembed"):
        try:
            return FastEmbedEmbedder(settings.embedding_model)
        except Exception as exc:  # missing extra, no network on first run, bad model name
            if choice == "fastembed":
                raise
            log.warning("Neural embedder unavailable (%s); using hashing embedder.", exc)
    return HashingEmbedder()


def load_reranker(settings: Settings) -> Reranker | None:
    if not settings.reranker_model:
        return None
    try:
        return FastEmbedReranker(settings.reranker_model)
    except Exception as exc:
        log.warning("Reranker unavailable (%s); continuing without it.", exc)
        return None
