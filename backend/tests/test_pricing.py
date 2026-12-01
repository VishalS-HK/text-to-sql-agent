"""Tests for the per-call cost calculation."""

from types import SimpleNamespace

import pytest

from app.pricing import call_cost


def usage(input=0, output=0, cache_read=0, cache_write=0):
    return SimpleNamespace(
        input_tokens=input,
        output_tokens=output,
        cache_read_input_tokens=cache_read,
        cache_creation_input_tokens=cache_write,
    )


def test_haiku_prices_each_token_kind():
    # 1M of each: $0.10 input + $0.01 cache read + $0.125 cache write + $0.50 output.
    # Under 100K prompt tokens per call, so scale down by 100 to stay in the base tier.
    cost = call_cost("claude-haiku-5-5", usage(10_000, 10_000, 10_000, 10_000))
    assert cost == pytest.approx((0.10 + 0.01 + 0.125 + 0.50) / 100)


def test_cache_reads_are_cheaper_than_fresh_input():
    fresh = call_cost("claude-haiku-5-5", usage(input=50_000))
    cached = call_cost("claude-haiku-5-5", usage(cache_read=50_000))
    assert cached == pytest.approx(fresh / 10)


def test_long_prompt_uses_long_context_rates():
    # 120K prompt tokens (cached ones count toward the tier): $0.50 / $2.50 per MTok.
    cost = call_cost("claude-haiku-5-5", usage(input=20_000, cache_read=100_000, output=1_000))
    assert cost == pytest.approx((20_000 * 0.50 + 100_000 * 0.05 + 1_000 * 2.50) / 1e6)


def test_missing_cache_fields_count_as_zero():
    u = SimpleNamespace(input_tokens=1_000_000, output_tokens=0)
    assert call_cost("claude-sonnet-5-5", u) == pytest.approx(2.00)


def test_unknown_model_has_no_cost():
    assert call_cost("some-future-model", usage(input=100)) is None
