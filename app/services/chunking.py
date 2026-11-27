"""Paragraph-aware chunking (~N tokens with overlap), keeping page numbers for citations."""

import re
from dataclasses import dataclass

from app.services.parsing import Page
from app.services.text import estimate_tokens


@dataclass
class ChunkDraft:
    index: int
    page: int | None
    text: str
    tokens: int


def _units(text: str) -> list[str]:
    """Split into paragraphs; split overlong paragraphs into sentences."""
    units: list[str] = []
    for para in re.split(r"\n\s*\n", text):
        para = re.sub(r"[ \t]+", " ", para).strip()
        if not para:
            continue
        if estimate_tokens(para) <= 200:
            units.append(para)
        else:
            units.extend(s for s in re.split(r"(?<=[.!?])\s+", para) if s)
    return units


def _split_long(unit: str, max_tokens: int) -> list[str]:
    words = unit.split()
    step = max(1, int(max_tokens / 1.33))
    return [" ".join(words[i : i + step]) for i in range(0, len(words), step)]


def chunk_pages(
    pages: list[Page], max_tokens: int = 500, overlap_tokens: int = 80
) -> list[ChunkDraft]:
    chunks: list[ChunkDraft] = []
    for page in pages:
        # Leave room for the carried overlap so overlap + unit always fits in one chunk.
        unit_budget = max(50, max_tokens - overlap_tokens)
        units: list[str] = []
        for u in _units(page.text):
            units.extend(_split_long(u, unit_budget) if estimate_tokens(u) > unit_budget else [u])

        current: list[str] = []
        current_tokens = 0
        for unit in units:
            t = estimate_tokens(unit)
            if current and current_tokens + t > max_tokens:
                text = "\n\n".join(current)
                chunks.append(ChunkDraft(len(chunks), page.number, text, current_tokens))
                # carry trailing units as overlap
                overlap: list[str] = []
                ot = 0
                for prev in reversed(current):
                    pt = estimate_tokens(prev)
                    if ot + pt > overlap_tokens:
                        break
                    overlap.insert(0, prev)
                    ot += pt
                if not overlap and overlap_tokens > 0:
                    # Last unit is bigger than the overlap budget: carry its tail words.
                    tail = " ".join(current[-1].split()[-int(overlap_tokens / 1.33) :])
                    overlap, ot = [tail], estimate_tokens(tail)
                if ot + t > max_tokens:
                    overlap, ot = [], 0
                current, current_tokens = overlap, ot
            current.append(unit)
            current_tokens += t
        if current:
            text = "\n\n".join(current)
            chunks.append(ChunkDraft(len(chunks), page.number, text, current_tokens))
    return chunks
