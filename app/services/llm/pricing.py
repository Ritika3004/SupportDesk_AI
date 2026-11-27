from decimal import Decimal

from app.services.llm.base import Usage

# USD per 1M tokens: (input, output, cache_read). Cache writes bill at 1.25x input.
PRICES: dict[str, tuple[Decimal, Decimal, Decimal]] = {
    "claude-opus-5-5": (Decimal("4"), Decimal("20"), Decimal("0.20")),
    "claude-sonnet-5-5": (Decimal("2"), Decimal("10"), Decimal("0.10")),
    "claude-haiku-5-5": (Decimal("0.10"), Decimal("0.50"), Decimal("0.01")),
    "claude-fable-5-2": (Decimal("8"), Decimal("40"), Decimal("0.20")),
    "fake": (Decimal("0"), Decimal("0"), Decimal("0")),
}

_MILLION = Decimal(1_000_000)


def estimate_cost(model: str, usage: Usage) -> Decimal:
    inp, out, cache_read = PRICES.get(model, PRICES["claude-opus-5-5"])
    cost = (
        Decimal(usage.input_tokens) * inp
        + Decimal(usage.output_tokens) * out
        + Decimal(usage.cache_read_tokens) * cache_read
        + Decimal(usage.cache_write_tokens) * inp * Decimal("1.25")
    ) / _MILLION
    return cost.quantize(Decimal("0.000001"))
