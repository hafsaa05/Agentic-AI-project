"""Unit tests for lesson/research cache keys and name personalization.

Storage helpers are not covered here — they are thin best-effort Mongo wrappers.
What matters, and what these tests pin down, is that two requests collide in the
cache exactly when they should: a wrong collision serves someone a lesson written
for a different audience, and a wrong miss silently costs a full generation.
"""

import pytest

from backend.lesson_cache import (
    NAME_PLACEHOLDER,
    depersonalize,
    lesson_key,
    name_bucket,
    normalize_topic,
    personalize,
    research_key,
)

BASE = dict(
    topic="Photosynthesis",
    age_group="18-25",
    difficulty="beginner",
    language="english",
    length="detailed",
    include_quiz=True,
    dsl_version=2,
    prompt_fingerprint="abc123",
    name_bucket_value="*",
)


def key(**overrides):
    return lesson_key(**{**BASE, **overrides})


# ── topic normalization ───────────────────────────────────────────

@pytest.mark.parametrize(
    "variant",
    ["photosynthesis", "Photosynthesis", "  PHOTOSYNTHESIS  ", "Photosynthesis!", "photo synthesis"],
)
def test_cosmetic_topic_variants_are_not_all_equal(variant):
    """Case, padding and punctuation fold together; a space inside the word does not."""
    normalized = normalize_topic(variant)
    if variant.strip().lower() == "photo synthesis":
        assert normalized != "photosynthesis"
    else:
        assert normalized == "photosynthesis"


def test_accents_are_folded():
    assert normalize_topic("Café Culture") == normalize_topic("Cafe Culture")


def test_word_order_is_significant():
    # "dog bites man" and "man bites dog" are different lessons — sorting the
    # words to improve the hit rate would be a correctness bug.
    assert normalize_topic("dog bites man") != normalize_topic("man bites dog")


def test_normalize_handles_empty_and_punctuation_only():
    assert normalize_topic("") == ""
    assert normalize_topic("!!!") == ""


# ── key identity ──────────────────────────────────────────────────

def test_same_request_produces_same_key():
    assert key() == key()
    assert key(topic="  photosynthesis! ") == key()


@pytest.mark.parametrize(
    "field,value",
    [
        ("topic", "respiration"),
        ("age_group", "6-10"),
        ("difficulty", "advanced"),
        ("language", "urdu"),
        ("length", "short"),
        ("include_quiz", False),
        ("web_search", False),
        ("dsl_version", 1),
        ("prompt_fingerprint", "def456"),
        ("name_bucket_value", "learner"),
    ],
)
def test_every_output_shaping_field_changes_the_key(field, value):
    assert key(**{field: value}) != key()


def test_grounded_key_is_unchanged_by_the_search_flag_existing():
    """Search ON must hash exactly as it did before the flag existed.

    The flag is appended to the key only when search is OFF. An unconditional
    part would rekey every lesson already in the cache — and every narration
    clip addressed by that key — the moment this shipped, for a default that
    behaves identically to what it replaced.
    """
    assert key(web_search=True) == lesson_key(**BASE)


def test_prompt_edit_invalidates_the_cache():
    """The trap this guards: editing a system prompt while the key ignores it
    means every later request keeps being served lessons built by the old prompt,
    silently and forever."""
    assert key(prompt_fingerprint="v2-edited") != key(prompt_fingerprint="v1")


def test_research_key_ignores_audience_but_not_topic_or_prompt():
    # Research is cached on topic alone so one grounded search serves every
    # age/difficulty/language variant — that reuse is the point.
    assert research_key("Photosynthesis", "fp1") == research_key("photosynthesis!", "fp1")
    assert research_key("Photosynthesis", "fp1") != research_key("Respiration", "fp1")
    assert research_key("Photosynthesis", "fp1") != research_key("Photosynthesis", "fp2")


# ── name buckets ──────────────────────────────────────────────────

def test_ordinary_name_shares_the_global_bucket():
    assert name_bucket("Ali", "photosynthesis") == "*"
    assert name_bucket("Sara", "the water cycle") == "*"


@pytest.mark.parametrize("generic", ["Learner", "student", "USER", "guest"])
def test_generic_names_get_their_own_bucket(generic):
    """"the learner sees the diagram" is a sentence, not a form of address —
    swapping it out would rewrite lesson prose."""
    assert name_bucket(generic, "photosynthesis") == generic.lower()


def test_name_occurring_in_the_topic_gets_a_private_bucket():
    # A lesson ABOUT Ali would otherwise have "Ali" rewritten to the placeholder
    # and then replaced with the next learner's name, corrupting the content.
    assert name_bucket("Ali", "Ali ibn Abi Talib") == "ali"


def test_empty_name_is_bucketed_not_shared():
    assert name_bucket("", "photosynthesis") == "anonymous"


# ── name placeholder round-trip ───────────────────────────────────

def _lesson(*narrations):
    return {"title": "T", "steps": [{"narration": n, "blocks": []} for n in narrations]}


def test_round_trip_swaps_the_learner_name():
    stored = depersonalize(_lesson("Good question, Ali — let's look closer."), "Ali")
    assert NAME_PLACEHOLDER in stored["steps"][0]["narration"]
    assert "Ali" not in stored["steps"][0]["narration"]

    served = personalize(stored, "Sara")
    assert served["steps"][0]["narration"] == "Good question, Sara — let's look closer."


def test_depersonalize_matches_whole_words_only():
    """Without word boundaries "Ali" would also match inside "Alice" and "quality"."""
    stored = depersonalize(_lesson("Alice tested the quality, Ali."), "Ali")
    narration = stored["steps"][0]["narration"]
    assert narration == f"Alice tested the quality, {NAME_PLACEHOLDER}."


def test_depersonalize_is_case_insensitive():
    stored = depersonalize(_lesson("Hey ALI, and hello Ali."), "Ali")
    assert "ALI" not in stored["steps"][0]["narration"]
    assert stored["steps"][0]["narration"].count(NAME_PLACEHOLDER) == 2


def test_depersonalize_leaves_board_content_alone():
    """Only narration is rewritten — a name-shaped word in a heading or quiz is
    far more likely to be real lesson content."""
    lesson = {
        "title": "Ali's Lesson",
        "steps": [{"narration": "Hi Ali!", "blocks": [{"block": "heading", "text": "Ali"}]}],
        "quizzes": [{"questions": [{"question": "Who is Ali?"}]}],
    }
    stored = depersonalize(lesson, "Ali")
    assert stored["title"] == "Ali's Lesson"
    assert stored["steps"][0]["blocks"][0]["text"] == "Ali"
    assert stored["quizzes"][0]["questions"][0]["question"] == "Who is Ali?"
    assert NAME_PLACEHOLDER in stored["steps"][0]["narration"]


def test_neither_direction_mutates_its_input():
    original = _lesson("Hi Ali!")
    depersonalize(original, "Ali")
    assert original["steps"][0]["narration"] == "Hi Ali!"

    stored = _lesson(f"Hi {NAME_PLACEHOLDER}!")
    personalize(stored, "Sara")
    assert stored["steps"][0]["narration"] == f"Hi {NAME_PLACEHOLDER}!"


def test_personalize_with_empty_name_removes_the_placeholder():
    """An empty name must not leave a literal "{{name}}" on screen."""
    served = personalize(_lesson(f"Good question, {NAME_PLACEHOLDER} — let's look."), "")
    assert NAME_PLACEHOLDER not in served["steps"][0]["narration"]
    assert served["steps"][0]["narration"] == "Good question — let's look."


def test_personalize_is_a_noop_without_a_placeholder():
    # Entries stored in a private name bucket are kept verbatim; serving one
    # must not alter it.
    lesson = _lesson("Hello Learner, welcome.")
    assert personalize(lesson, "Sara") == lesson


def test_round_trip_survives_a_regex_special_character_in_the_name():
    stored = depersonalize(_lesson("Hi A. J. (Jr.)!"), "A. J. (Jr.)")
    assert NAME_PLACEHOLDER in stored["steps"][0]["narration"]


def test_steps_without_narration_are_skipped():
    lesson = {"steps": [{"blocks": []}, {"narration": None}]}
    assert depersonalize(lesson, "Ali") == lesson
    assert personalize(lesson, "Sara") == lesson
