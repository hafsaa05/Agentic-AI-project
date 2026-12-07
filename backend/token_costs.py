"""Model pricing table and cost estimation for the agent pipeline.

Prices are USD per 1,000,000 tokens (Gemini Developer API, July 2026). They turn
the raw token counts already recorded in usage_events into money, which is the
only unit that makes an optimization decision obvious.

Two details are easy to get wrong and each changes the answer a lot:

1. Gemini's ``prompt_token_count`` ALREADY INCLUDES ``cached_content_token_count``.
   Billing splits them — the cached part is charged at roughly 10% of the input
   rate. Counting cached tokens at the full input rate overstates cost on every
   cache hit, i.e. exactly when we want the number to be trustworthy.
2. Grounding with Google Search is billed PER PROMPT, not per token
   ($35 / 1,000 grounded prompts). On a research call that flat fee dwarfs the
   token cost, so it has to be added separately or the research agent looks
   several times cheaper than it really is.

Prices move. Override any model from .env without a code change:

    TOKEN_PRICE_OVERRIDES=gemini-3-flash-preview:0.50/4.00/0.05

(comma-separated ``model:input/output/cached_input``, USD per 1M tokens.)
"""

import logging
import os
from dataclasses import dataclass

from backend.config import DO_FALLBACK_MODEL, GROQ_MODEL

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class ModelPrice:
    """USD per 1,000,000 tokens."""

    input: float
    output: float
    cached_input: float


# Grounding with Google Search: $35 per 1,000 grounded prompts, after a free
# daily allowance (1,500 requests/day at time of writing). We always price it —
# a free-tier discount that silently disappears at scale is not something the
# dashboard should hide.
GROUNDED_PROMPT_USD = 0.035

# Keyed by model-name PREFIX. Lookup takes the longest matching prefix, so dated
# and preview variants ("gemini-2.5-flash-preview-09-2025") price correctly
# without needing their own row.
PRICES: dict[str, ModelPrice] = {
    # Verified against ai.google.dev/gemini-api/docs/pricing (August 2026).
    #
    # Watch the generation numbers: 3.5 Flash is NOT a cheaper 3.7 Flash. It is
    # 2x the input and 2.4x the output price. Without these rows the 3.5 models
    # fell through to DEFAULT_PRICE and every lesson was reported at roughly a
    # quarter of what it actually cost.
    "gemini-3.7-flash": ModelPrice(0.75, 3.75, 0.075),
    "gemini-3.6-flash": ModelPrice(0.75, 3.75, 0.075),
    # 3.5 Flash-Lite has no context-cache tier at all. Priced here at the full
    # input rate rather than a token amount Google does not offer: if cached
    # tokens ever show up for it, over-reporting is the safe direction.
    "gemini-3.5-flash-lite": ModelPrice(0.30, 2.50, 0.30),
    "gemini-3.5-flash": ModelPrice(1.50, 9.00, 0.15),
    "gemini-2.5-flash-lite": ModelPrice(0.10, 0.40, 0.01),
    "gemini-2.5-flash": ModelPrice(0.30, 2.50, 0.03),
    # Text-to-speech: text in, audio out. Keyed on the FULL deployed name: the
    # marker is a suffix ("...-preview-tts") and lookup matches prefixes, so the
    # shorter "gemini-2.5-flash-tts" key below matches nothing that exists and
    # the real TTS calls were falling through to the plain flash row at a
    # quarter of the true output price.
    "gemini-2.5-flash-preview-tts": ModelPrice(0.50, 10.00, 0.05),
    "gemini-2.5-flash-tts": ModelPrice(0.50, 10.00, 0.05),
    # Live API native audio. Audio tokens run ~25 per second of speech, so a
    # 5-minute narration is ~7,500 output tokens. APPROXIMATE — Google documents
    # Live pricing per modality and the 2.5 native-audio preview is not broken
    # out separately; override via TOKEN_PRICE_OVERRIDES once you see real bills.
    "gemini-2.5-flash-native-audio": ModelPrice(3.00, 12.00, 0.30),
    # Groq fallback. Priced at Groq's published on-demand rate rather than $0: the
    # free tier is a quota, not a discount, and a fallback that reports zero cost
    # would make an outage look free on the dashboard. No cached-input tier.
    "openai/gpt-oss-120b": ModelPrice(0.15, 0.75, 0.15),
    # Claude fallback (Anthropic first-party rates, claude-api skill pricing table).
    # No cache reads/writes on this path (single-shot fallback calls, no cache_control).
    "claude-sonnet-5": ModelPrice(2.00, 10.00, 0.20),
    "claude-haiku-4-5": ModelPrice(1.00, 5.00, 0.10),  # the everyday rung; Sonnet is the max/search tier
}

# Used when a model name matches nothing above. Deliberately the flash price
# rather than zero: an unknown model silently costing $0 would hide a
# regression, and under-reporting is the more dangerous direction.
DEFAULT_PRICE = ModelPrice(0.30, 2.50, 0.03)

_warned_unknown: set[str] = set()


def _load_overrides() -> None:
    """Merge TOKEN_PRICE_OVERRIDES into PRICES. Malformed entries are skipped
    with a warning — a typo in .env must not take the backend down."""
    raw = os.getenv("TOKEN_PRICE_OVERRIDES", "").strip()
    if not raw:
        return
    for entry in raw.split(","):
        entry = entry.strip()
        if not entry:
            continue
        try:
            name, prices = entry.split(":", 1)
            inp, out, cached = (float(p) for p in prices.split("/"))
            PRICES[name.strip().lower()] = ModelPrice(inp, out, cached)
        except (ValueError, TypeError):
            logger.warning("Ignoring malformed TOKEN_PRICE_OVERRIDES entry: %r", entry)


_load_overrides()


def normalize_model(model: str | None) -> str:
    """Strip the optional 'models/' API prefix and lowercase."""
    name = (model or "").strip().lower()
    if name.startswith("models/"):
        name = name[len("models/") :]
    return name


def price_for(model: str | None) -> ModelPrice:
    """Resolve a model name to its price via longest-prefix match."""
    name = normalize_model(model)
    if not name:
        return DEFAULT_PRICE
    best: str | None = None
    for prefix in PRICES:
        if name.startswith(prefix) and (best is None or len(prefix) > len(best)):
            best = prefix
    if best is None:
        if name not in _warned_unknown:
            _warned_unknown.add(name)
            logger.warning("No price for model %r — using default %s", name, DEFAULT_PRICE)
        return DEFAULT_PRICE
    return PRICES[best]


# ── Provider attribution ─────────────────────────────────────────
# Which vendor's quota a run actually consumed. Derived from the model name
# already recorded on every usage event rather than tracked as a separate field:
# the fallback chain writes the real model it answered with, so the model name IS
# the provider record — including for rows written before this existed.
#
# GROQ_MODEL and DO_FALLBACK_MODEL are resolved from config rather than guessed
# from a prefix, because both default to a Llama-family name ("openai/gpt-oss-120b"
# vs "llama3.3-70b-instruct" today, but either can be overridden to a plain
# llama-* id). Without the exact match an override silently books Groq's tokens
# against DigitalOcean's quota, which is the one number this panel exists to keep
# honest.

# Stable keys -> what the admin panel calls them.
PROVIDER_LABELS: dict[str, str] = {
    "claude": "Claude (Anthropic)",
    "gemini": "Gemini (Google)",
    "groq": "Groq",
    "digitalocean": "DigitalOcean",
    "unknown": "Unknown model",
    "none": "No model (cache hit)",
}

# The three providers the app pays real attention to. Always reported, even at
# zero: an absent row reads as "not used yet" only if you know the row exists.
CORE_PROVIDERS = ("gemini", "claude", "groq")

# Longest-prefix wins, same rule as PRICES.
_PROVIDER_PREFIXES: dict[str, str] = {
    "gemini": "gemini",
    "claude": "claude",
    "anthropic.claude": "claude",  # Bedrock-style ids, if we ever route through one
    "openai/gpt-oss": "groq",
    "qwen/": "groq",
    "moonshotai/": "groq",
    "deepseek-r1-distill": "groq",
    "llama-3": "groq",   # Groq's own naming uses a hyphen: llama-3.3-70b-versatile
    "llama3": "digitalocean",  # DO's naming does not: llama3.3-70b-instruct
}


def provider_for(model: str | None) -> str:
    """Resolve a recorded model name to the provider whose quota it spent.

    Returns ``"none"`` for the empty model that ``record_cache_hit`` writes — a
    lesson served from cache called nobody — and ``"unknown"`` for a real model
    name with no mapping, so a new provider shows up as an unlabelled row instead
    of being quietly folded into an existing one.
    """
    name = normalize_model(model)
    if not name:
        return "none"
    # Exact config matches first: see the note above on Llama-family collisions.
    if name == normalize_model(GROQ_MODEL):
        return "groq"
    if name == normalize_model(DO_FALLBACK_MODEL):
        return "digitalocean"
    best: str | None = None
    for prefix in _PROVIDER_PREFIXES:
        if name.startswith(prefix) and (best is None or len(prefix) > len(best)):
            best = prefix
    return _PROVIDER_PREFIXES[best] if best else "unknown"


def provider_label(provider: str) -> str:
    return PROVIDER_LABELS.get(provider, provider)


def estimate_cost(
    model: str | None,
    *,
    input_tokens: int = 0,
    output_tokens: int = 0,
    cached_tokens: int = 0,
    grounded_prompts: int = 0,
) -> float:
    """Estimate USD for one model call.

    ``input_tokens`` is Gemini's ``prompt_token_count`` — the TOTAL, cached part
    included. ``cached_tokens`` is the cached subset; it is billed at the cached
    rate and subtracted from the full-rate portion. Passing a cached count larger
    than the prompt count (which would imply negative billable input) is clamped
    to zero rather than credited.
    """
    p = price_for(model)
    cached = max(0, int(cached_tokens))
    total_in = max(0, int(input_tokens))
    billable_in = max(0, total_in - cached)

    cost = (
        billable_in * p.input
        + cached * p.cached_input
        + max(0, int(output_tokens)) * p.output
    ) / 1_000_000.0
    cost += max(0, int(grounded_prompts)) * GROUNDED_PROMPT_USD
    return round(cost, 8)


def usage_from_metadata(usage) -> dict | None:
    """Normalize a google-genai ``usage_metadata`` object into our usage dict.

    Returns None when there is no usage to record, so callers can keep using the
    existing ``if usage:`` shape. The ``cached`` key is what Phase 0 exists for:
    without it there is no way to tell whether the implicit-cache discount is
    actually landing.
    """
    if not usage:
        return None
    return {
        "input": int(getattr(usage, "prompt_token_count", 0) or 0),
        "output": int(getattr(usage, "candidates_token_count", 0) or 0),
        "total": int(getattr(usage, "total_token_count", 0) or 0),
        "cached": int(getattr(usage, "cached_content_token_count", 0) or 0),
    }
