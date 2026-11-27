"""Embedding providers. Anthropic has no embeddings endpoint, so the default is a
local ONNX model via fastembed (BAAI/bge-small-en-v1.5, 384-d, no API key).
"""

import asyncio
import hashlib
import math
from functools import lru_cache
from typing import Protocol

from app.core.config import get_settings
from app.models.entities import EMBEDDING_DIM
from app.services.text import STOPWORDS, tokenize


class Embedder(Protocol):
    dim: int

    async def embed_documents(self, texts: list[str]) -> list[list[float]]: ...
    async def embed_query(self, text: str) -> list[float]: ...


class HashEmbedder:
    """Deterministic feature-hashing embedder (unigrams + bigrams). Tests/CI only."""

    def __init__(self, dim: int = EMBEDDING_DIM):
        self.dim = dim

    def _embed(self, text: str) -> list[float]:
        words = [w for w in tokenize(text) if w not in STOPWORDS]
        feats = words + [f"{a}_{b}" for a, b in zip(words, words[1:], strict=False)]
        vec = [0.0] * self.dim
        for f in feats:
            h = int.from_bytes(hashlib.md5(f.encode()).digest()[:8], "big")
            vec[h % self.dim] += 1.0 if (h >> 63) & 1 else -1.0
        norm = math.sqrt(sum(v * v for v in vec)) or 1.0
        return [v / norm for v in vec]

    async def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return [self._embed(t) for t in texts]

    async def embed_query(self, text: str) -> list[float]:
        return self._embed(text)


class FastEmbedEmbedder:
    def __init__(self, model_name: str, dim: int = EMBEDDING_DIM):
        from fastembed import TextEmbedding

        self.model = TextEmbedding(model_name=model_name)
        self.dim = dim

    async def embed_documents(self, texts: list[str]) -> list[list[float]]:
        def run() -> list[list[float]]:
            return [v.tolist() for v in self.model.passage_embed(texts)]

        return await asyncio.to_thread(run)

    async def embed_query(self, text: str) -> list[float]:
        def run() -> list[float]:
            return next(iter(self.model.query_embed([text]))).tolist()

        return await asyncio.to_thread(run)


@lru_cache
def get_embedder() -> Embedder:
    s = get_settings()
    if s.embedding_provider == "hash":
        return HashEmbedder()
    return FastEmbedEmbedder(s.embedding_model)
