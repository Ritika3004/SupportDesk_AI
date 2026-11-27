import asyncio
from functools import lru_cache
from typing import Protocol

from app.core.config import get_settings
from app.services.text import content_words


class Reranker(Protocol):
    name: str

    async def score(self, query: str, passages: list[str], priors: list[float]) -> list[float]: ...


class NoReranker:
    name = "none"

    async def score(self, query: str, passages: list[str], priors: list[float]) -> list[float]:
        return priors


class LexicalReranker:
    """Blend of retrieval prior and query-term coverage. Cheap, dependency-free."""

    name = "lexical"

    async def score(self, query: str, passages: list[str], priors: list[float]) -> list[float]:
        q = content_words(query)
        out = []
        for passage, prior in zip(passages, priors, strict=True):
            coverage = len(q & content_words(passage)) / max(len(q), 1)
            out.append(0.5 * prior + 0.5 * coverage)
        return out


class CrossEncoderReranker:
    name = "cross_encoder"

    def __init__(self, model_name: str):
        from fastembed.rerank.cross_encoder import TextCrossEncoder

        self.model = TextCrossEncoder(model_name=model_name)

    async def score(self, query: str, passages: list[str], priors: list[float]) -> list[float]:
        if not passages:
            return []

        def run() -> list[float]:
            return [float(s) for s in self.model.rerank(query, passages)]

        return await asyncio.to_thread(run)


def build_reranker(name: str) -> Reranker:
    if name == "cross_encoder":
        return CrossEncoderReranker(get_settings().reranker_model)
    if name == "lexical":
        return LexicalReranker()
    return NoReranker()


@lru_cache
def get_reranker() -> Reranker:
    return build_reranker(get_settings().reranker)
