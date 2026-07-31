"""Pricing tables and token estimation.

Rates are USD per million tokens and intentionally live in one editable dict.
Prompt-cache economics follow the published Anthropic model: writing a cache
prefix costs ~1.25x the base input rate, replaying it costs ~10% of the base
input rate. Caching lowers the price per replayed token, not the number of
tokens replayed.
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class ModelPrice:
    name: str
    input_per_mtok: float
    output_per_mtok: float
    cache_write_mult: float = 1.25
    cache_read_mult: float = 0.10


PRICES = {
    "opus": ModelPrice("opus", 15.0, 75.0),
    "sonnet": ModelPrice("sonnet", 3.0, 15.0),
    "haiku": ModelPrice("haiku", 1.0, 5.0),
}

CHARS_PER_TOKEN = 4.0


def estimate_tokens(text_or_chars) -> int:
    """Rough token estimate: ~4 characters per token for English text and code."""
    n = len(text_or_chars) if isinstance(text_or_chars, str) else int(text_or_chars)
    return max(0, round(n / CHARS_PER_TOKEN))


def price(model: str) -> ModelPrice:
    try:
        return PRICES[model]
    except KeyError:
        raise KeyError(f"unknown model {model!r}; add it to costaudit.pricing.PRICES") from None
