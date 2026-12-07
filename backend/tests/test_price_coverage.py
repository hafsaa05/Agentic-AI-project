"""Every model the app can actually call must have a real price row.

Two live bugs motivated this. `gemini-3.5-flash` became the default and had no
row at all, so lessons were costed at DEFAULT_PRICE — about a quarter of the
truth. And the TTS row was keyed `gemini-2.5-flash-tts` while the deployed name
is `gemini-2.5-flash-preview-tts`; since lookup matches PREFIXES and the marker
is a SUFFIX, the row matched nothing and speech was billed at flash rates.

Neither surfaced as an error. `price_for` logs once and returns a plausible
number, so the dashboard just quietly under-reported. This test is the thing
that fails instead.
"""

import pytest

from backend import config
from backend.token_costs import DEFAULT_PRICE, PRICES, price_for

# Every model name config can hand to an API client.
CONFIGURED_MODELS = [
    config.GEMINI_RESEARCH_MODEL,
    config.GEMINI_LESSON_MODEL,
    config.GEMINI_QUIZ_MODEL,
    config.GEMINI_RESEARCH_MODEL_DOWNGRADE,
    config.GEMINI_LESSON_MODEL_DOWNGRADE,
    config.GEMINI_QUIZ_MODEL_DOWNGRADE,
    config.GEMINI_TTS_MODEL,
    config.GROQ_MODEL,
]


@pytest.mark.parametrize("model", CONFIGURED_MODELS)
def test_configured_model_has_its_own_price_row(model):
    assert price_for(model) is not DEFAULT_PRICE, (
        f"{model!r} falls through to DEFAULT_PRICE — add a row to token_costs.PRICES"
    )


@pytest.mark.parametrize("model", CONFIGURED_MODELS)
def test_configured_model_is_not_priced_as_a_different_family(model):
    """A prefix row from another tier is worse than no row: it looks correct."""
    name = model.strip().lower()
    matched = max((p for p in PRICES if name.startswith(p)), key=len)
    # The matched row must not be a strict-prefix stand-in for a tier that
    # prices differently — speech and lite models both failed this before.
    if matched != name:
        assert price_for(matched) == price_for(name), (
            f"{model!r} is priced by the shorter row {matched!r}, which is a "
            f"different tier ({price_for(matched)} vs the row it needs)"
        )


def test_tts_is_not_priced_as_plain_flash():
    assert price_for(config.GEMINI_TTS_MODEL).output > price_for("gemini-2.5-flash").output


def test_the_3_5_models_are_not_cheaper_than_3_7():
    """3.5 Flash costs MORE than 3.7 Flash. Guards against a 'newer = pricier'
    assumption creeping back into the table."""
    assert price_for("gemini-3.5-flash").output > price_for("gemini-3.7-flash").output
