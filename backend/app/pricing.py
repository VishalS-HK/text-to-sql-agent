"""What one Claude API call costs, in US dollars, from its usage block.

For logs and evals only: cost is never returned by the API or shown in the frontend.

Prices are per million tokens, Anthropic first-party API, as of 2026-11. Check the
pricing page when changing models: https://platform.claude.com/docs/en/about-claude/pricing
"""

import logging
from typing import Any, NamedTuple

log = logging.getLogger(__name__)


class Price(NamedTuple):
    input: float
    output: float
    cache_read: float = 0.1  # times the input rate
    # Prompts over `long_context_from` tokens are billed at these rates instead.
    long_input: float | None = None
    long_output: float | None = None
    long_context_from: int | None = None


PRICES = {
    "claude-haiku-5-5": Price(0.10, 0.50, 0.1, 0.50, 2.50, 100_000),
    "claude-sonnet-5-5": Price(2.00, 10.00, cache_read=0.05),
    "claude-opus-5-5": Price(4.00, 20.00, cache_read=0.05),
}
CACHE_WRITE = 1.25  # times the input rate, for the 5-minute cache we use


def call_cost(model: str, usage: Any) -> float | None:
    """Cost of one Messages API call, or None for a model missing from PRICES."""
    price = PRICES.get(model)
    if price is None:
        log.warning("no price for model %s; cost not tracked", model)
        return None
    uncached = usage.input_tokens
    cache_read = getattr(usage, "cache_read_input_tokens", None) or 0
    cache_write = getattr(usage, "cache_creation_input_tokens", None) or 0

    input_rate, output_rate = price.input, price.output
    # The tier is chosen by the whole prompt, cached parts included.
    prompt_tokens = uncached + cache_read + cache_write
    if price.long_context_from and prompt_tokens > price.long_context_from:
        input_rate, output_rate = price.long_input, price.long_output

    dollars = (
        uncached * input_rate
        + cache_read * input_rate * price.cache_read
        + cache_write * input_rate * CACHE_WRITE
        + usage.output_tokens * output_rate
    )
    return dollars / 1_000_000
