"""Unit tests for lesson_generator's research trimming and usage normalization."""

from types import SimpleNamespace

from backend.lesson_generator import (
    LESSON_FINGERPRINT,
    MAX_RESEARCH_CHARS,
    RESEARCH_FINGERPRINT,
    _summarize_usage,
    _trim_research,
)


# ── research trimming ─────────────────────────────────────────────

def test_short_research_is_untouched():
    text = "PART 1 facts\nPART 2 diagram plan\nPART 3 scenes"
    assert _trim_research(text) == text


def test_research_at_the_limit_is_untouched():
    text = "x" * MAX_RESEARCH_CHARS
    assert _trim_research(text) == text


def test_trimmed_research_respects_the_limit():
    assert len(_trim_research("word " * 5000)) <= MAX_RESEARCH_CHARS


def test_trim_keeps_the_diagram_plan_at_the_end():
    """RESEARCH_PROMPT puts the DIAGRAM PLAN and SCENE BREAKDOWN last, and those
    are what the board is built from. A head-only truncation — the obvious
    implementation — would silently degrade every diagram."""
    text = (
        "PART 1 — FACTUAL RESEARCH\n"
        + "filler fact line\n" * 2000
        + "PART 2 — DIAGRAM PLAN\nflow: evaporation, condensation, precipitation\n"
        "PART 3 — SCENE BREAKDOWN\nScene 1 overview"
    )
    trimmed = _trim_research(text)

    assert "PART 2 — DIAGRAM PLAN" in trimmed
    assert "PART 3 — SCENE BREAKDOWN" in trimmed
    assert "evaporation, condensation, precipitation" in trimmed
    assert "PART 1 — FACTUAL RESEARCH" in trimmed
    assert len(trimmed) <= MAX_RESEARCH_CHARS


def test_trim_marks_where_content_was_dropped():
    trimmed = _trim_research("line of research\n" * 2000)
    assert "trimmed" in trimmed


def test_trim_handles_text_with_no_newlines():
    trimmed = _trim_research("x" * (MAX_RESEARCH_CHARS * 2))
    assert len(trimmed) <= MAX_RESEARCH_CHARS
    assert trimmed.startswith("x")
    assert trimmed.endswith("x")


# ── fingerprints ──────────────────────────────────────────────────

def test_fingerprints_are_stable_and_distinct():
    assert LESSON_FINGERPRINT and RESEARCH_FINGERPRINT
    # Different prompt sets must not collide, or a research-prompt edit would
    # invalidate lessons (and vice versa).
    assert LESSON_FINGERPRINT != RESEARCH_FINGERPRINT


# ── usage normalization ───────────────────────────────────────────

def test_gemini_usage_is_normalized_and_logs_the_cached_count():
    usage = SimpleNamespace(
        prompt_token_count=5_400,
        candidates_token_count=7_000,
        total_token_count=12_400,
        cached_content_token_count=2_309,
    )
    d, model, log = _summarize_usage(usage, None)

    assert d == {"input": 5_400, "output": 7_000, "total": 12_400, "cached": 2_309}
    assert model is None, "Gemini path prices at the configured Gemini model"
    assert "cached=2309" in log


def test_cached_zero_is_still_logged():
    """A persistent cached=0 is the only visible sign that implicit prompt
    caching stopped discounting the repeated system prompt."""
    usage = SimpleNamespace(prompt_token_count=100, candidates_token_count=10, total_token_count=110)
    _, _, log = _summarize_usage(usage, None)
    assert "cached=0" in log


def test_fallback_usage_reports_its_own_model_separately():
    fallback = {"input": 900, "output": 400, "total": 1_300, "model": "llama-3.3-70b-versatile"}
    d, model, log = _summarize_usage(None, fallback)

    assert model == "llama-3.3-70b-versatile"
    # The provider name must not ride inside the usage dict — Langfuse types
    # that payload as numbers.
    assert d == {"input": 900, "output": 400, "total": 1_300, "cached": 0}
    assert all(isinstance(v, int) for v in d.values())
    assert "(fallback)" in log


def test_gemini_usage_wins_over_a_stale_fallback_dict():
    usage = SimpleNamespace(prompt_token_count=10, candidates_token_count=2, total_token_count=12)
    d, model, _ = _summarize_usage(usage, {"input": 999, "output": 999, "total": 999})
    assert d["input"] == 10 and model is None


def test_no_usage_at_all_yields_nothing_to_record():
    assert _summarize_usage(None, None) == (None, None, "")
