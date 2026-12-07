"""Unit tests for model pricing and cost estimation."""

from types import SimpleNamespace

import pytest

from backend import token_costs
from backend.token_costs import (
    DEFAULT_PRICE,
    GROUNDED_PROMPT_USD,
    ModelPrice,
    estimate_cost,
    normalize_model,
    price_for,
    provider_for,
    usage_from_metadata,
)

FLASH = token_costs.PRICES["gemini-2.5-flash"]
LITE = token_costs.PRICES["gemini-2.5-flash-lite"]


# ── model resolution ──────────────────────────────────────────────

def test_exact_model_name_resolves():
    assert price_for("gemini-2.5-flash") == FLASH


def test_longest_prefix_wins_so_lite_is_not_priced_as_flash():
    # "gemini-2.5-flash-lite" also startswith "gemini-2.5-flash"; the longer
    # prefix has to win or the cheap quiz model is billed at 6x its real rate.
    assert price_for("gemini-2.5-flash-lite") == LITE
    assert LITE.output < FLASH.output


def test_dated_preview_variant_resolves_by_prefix():
    assert price_for("gemini-2.5-flash-preview-09-2025") == FLASH


def test_models_api_prefix_is_stripped():
    assert normalize_model("models/Gemini-2.5-Flash") == "gemini-2.5-flash"
    assert price_for("models/gemini-2.5-flash") == FLASH


@pytest.mark.parametrize("name", [None, "", "   ", "llama-3.3-70b-versatile"])
def test_unknown_or_missing_model_falls_back_to_default(name):
    # Must not raise, and must not price at zero — an unknown model silently
    # costing nothing would hide a regression.
    assert price_for(name) == DEFAULT_PRICE
    assert DEFAULT_PRICE.input > 0


# ── cost math ─────────────────────────────────────────────────────

def test_uncached_cost_is_input_plus_output():
    cost = estimate_cost("gemini-2.5-flash", input_tokens=10_000, output_tokens=1_000)
    expected = (10_000 * FLASH.input + 1_000 * FLASH.output) / 1_000_000
    assert cost == pytest.approx(expected)


def test_cached_tokens_are_discounted_not_double_counted():
    """prompt_token_count INCLUDES the cached subset — the cached part must be
    billed once, at the cached rate, and removed from the full-rate portion."""
    cost = estimate_cost(
        "gemini-2.5-flash", input_tokens=10_000, output_tokens=1_000, cached_tokens=8_000
    )
    expected = (
        2_000 * FLASH.input + 8_000 * FLASH.cached_input + 1_000 * FLASH.output
    ) / 1_000_000
    assert cost == pytest.approx(expected)

    naive = estimate_cost("gemini-2.5-flash", input_tokens=10_000, output_tokens=1_000)
    assert cost < naive, "a cache hit must cost less than the same call uncached"


def test_fully_cached_prompt_costs_about_a_tenth_of_the_input():
    """The advertised implicit-cache discount is ~90% off input tokens."""
    cached = estimate_cost("gemini-2.5-flash", input_tokens=5_000, cached_tokens=5_000)
    uncached = estimate_cost("gemini-2.5-flash", input_tokens=5_000)
    assert cached == pytest.approx(uncached * (FLASH.cached_input / FLASH.input))


def test_cached_larger_than_input_clamps_and_never_credits():
    cost = estimate_cost("gemini-2.5-flash", input_tokens=100, cached_tokens=9_999)
    assert cost >= 0


def test_grounded_prompt_flat_fee_is_added_per_prompt():
    tokens_only = estimate_cost("gemini-2.5-flash", input_tokens=20_000, output_tokens=2_500)
    grounded = estimate_cost(
        "gemini-2.5-flash", input_tokens=20_000, output_tokens=2_500, grounded_prompts=1
    )
    assert grounded == pytest.approx(tokens_only + GROUNDED_PROMPT_USD)
    # The whole reason it is tracked separately: on a research call the flat fee
    # is larger than every token in the request combined.
    assert GROUNDED_PROMPT_USD > tokens_only


def test_zero_and_negative_counts_are_safe():
    assert estimate_cost("gemini-2.5-flash") == 0.0
    assert estimate_cost("gemini-2.5-flash", input_tokens=-5, output_tokens=-5) == 0.0


# ── usage_metadata normalization ──────────────────────────────────

def test_usage_from_metadata_extracts_cached_count():
    usage = SimpleNamespace(
        prompt_token_count=5_400,
        candidates_token_count=7_000,
        total_token_count=12_400,
        cached_content_token_count=2_309,
    )
    assert usage_from_metadata(usage) == {
        "input": 5_400,
        "output": 7_000,
        "total": 12_400,
        "cached": 2_309,
    }


def test_usage_from_metadata_returns_none_when_absent():
    assert usage_from_metadata(None) is None


def test_usage_from_metadata_defaults_missing_and_none_fields_to_zero():
    """Older responses omit cached_content_token_count entirely, and the SDK can
    hand back None instead of 0 — neither may raise or produce None counts."""
    usage = SimpleNamespace(prompt_token_count=100, candidates_token_count=None)
    assert usage_from_metadata(usage) == {
        "input": 100,
        "output": 0,
        "total": 0,
        "cached": 0,
    }


# ── .env price overrides ──────────────────────────────────────────

def test_override_replaces_price(monkeypatch):
    saved = dict(token_costs.PRICES)
    try:
        monkeypatch.setenv("TOKEN_PRICE_OVERRIDES", "gemini-3-flash-preview:0.50/4.00/0.05")
        token_costs._load_overrides()
        assert price_for("gemini-3-flash-preview") == ModelPrice(0.50, 4.00, 0.05)
    finally:
        token_costs.PRICES.clear()
        token_costs.PRICES.update(saved)


def test_malformed_override_is_skipped_without_raising(monkeypatch):
    saved = dict(token_costs.PRICES)
    try:
        monkeypatch.setenv("TOKEN_PRICE_OVERRIDES", "broken-entry,also:bad/values,x:1/2/3")
        token_costs._load_overrides()  # must not raise — a .env typo cannot take the backend down
        assert price_for("x") == ModelPrice(1.0, 2.0, 3.0)
        assert price_for("broken-entry") == DEFAULT_PRICE
    finally:
        token_costs.PRICES.clear()
        token_costs.PRICES.update(saved)


# ── provider attribution ──────────────────────────────────────────
# The admin dashboard sums tokens per vendor so each quota can be managed
# separately. Every one of these is a way that sum silently lands on the wrong
# vendor — the failure mode is a plausible number, never an error.

@pytest.mark.parametrize(
    ("model", "expected"),
    [
        ("gemini-3.5-flash", "gemini"),
        ("gemini-2.5-flash-preview-tts", "gemini"),
        ("models/gemini-2.5-flash", "gemini"),   # API prefix must not defeat the match
        ("claude-sonnet-5", "claude"),
        ("claude-haiku-4-5", "claude"),
        ("openai/gpt-oss-120b", "groq"),
        ("qwen/qwen3-32b", "groq"),
    ],
)
def test_model_maps_to_its_provider(model, expected):
    assert provider_for(model) == expected


def test_configured_groq_and_do_models_do_not_collide():
    """Both default to a Llama-family id, and DO's differs from Groq's only by a
    hyphen. Prefix matching alone puts one vendor's tokens on the other."""
    from backend import config

    assert provider_for(config.GROQ_MODEL) == "groq"
    assert provider_for(config.DO_FALLBACK_MODEL) == "digitalocean"
    assert provider_for("llama-3.3-70b-versatile") == "groq"
    assert provider_for("llama3.3-70b-instruct") == "digitalocean"


def test_cache_hit_has_no_provider():
    """record_cache_hit writes model="" — a lesson served from cache spent no
    vendor's quota and must not be counted against one."""
    assert provider_for("") == "none"
    assert provider_for(None) == "none"


def test_unmapped_model_is_unknown_not_folded_into_a_known_provider():
    assert provider_for("some-new-vendor-model-v1") == "unknown"


def test_every_core_provider_has_a_label():
    from backend.token_costs import CORE_PROVIDERS, provider_label

    for key in CORE_PROVIDERS:
        assert provider_label(key) != key, f"{key!r} has no display label"
