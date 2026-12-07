"""Gemini API key rotation and per-key cooldowns.

Without rotation the runner list is walked from index 0 every request: key 1
serves everything and keys 2-3 are cold spares. Free-tier quota is per key, so
that is one key's worth of capacity with two idle — and once key 1 exhausts,
every later request burns a guaranteed-failed call on it before reaching key 2.

These tests pin the two properties that make rotation safe rather than merely
different: models must stay in their configured order, and no key may ever be
dropped from the attempt list.
"""

import itertools
from types import SimpleNamespace

import pytest

import backend.lesson_generator as lg

PRIMARY = "gemini-3.5-flash"
DOWNGRADE = "gemini-2.5-flash"
KEYS = ["key-a", "key-b", "key-c"]


def _runner(model: str, api_key: str):
    """Stand-in for an ADK Runner — _ordered_runners only reads agent.model."""
    return SimpleNamespace(agent=SimpleNamespace(
        model=SimpleNamespace(model=model, api_key=api_key)))


def _chain():
    return ([_runner(PRIMARY, k) for k in KEYS]
            + [_runner(DOWNGRADE, k) for k in KEYS])


def _order(runners):
    return [lg._runner_identity(r) for r in runners]


@pytest.fixture(autouse=True)
def _fresh_rotation_state(monkeypatch):
    """Rotation state is module-level and deliberately survives requests, so each
    test has to start from a known cursor and an empty cooldown map."""
    monkeypatch.setattr(lg, "_key_cursor", itertools.count())
    monkeypatch.setattr(lg, "_key_cooldowns", {})
    monkeypatch.setattr(lg, "GEMINI_KEY_ROTATION", True)
    monkeypatch.setattr(lg, "GEMINI_KEY_COOLDOWN_SECONDS", 900)
    yield


# ── rotation ──────────────────────────────────────────────────────

def test_consecutive_requests_start_on_different_keys():
    firsts = [_order(lg._ordered_runners(_chain(), now=0.0))[0][1] for _ in range(3)]
    assert firsts == KEYS, firsts


def test_rotation_wraps_back_around():
    firsts = [_order(lg._ordered_runners(_chain(), now=0.0))[0][1] for _ in range(4)]
    assert firsts[3] == firsts[0]


def test_rotation_can_be_switched_off(monkeypatch):
    monkeypatch.setattr(lg, "GEMINI_KEY_ROTATION", False)
    firsts = [_order(lg._ordered_runners(_chain(), now=0.0))[0][1] for _ in range(3)]
    assert firsts == [KEYS[0]] * 3


# ── model order is not negotiable ─────────────────────────────────

def test_rotation_never_promotes_the_downgrade_model():
    # Rotating the FLAT list would reorder models too, letting a request reach the
    # 2.5 rung with 3.5 keys still untried — which defeats having a primary model.
    for _ in range(5):
        models = [m for m, _k in _order(lg._ordered_runners(_chain(), now=0.0))]
        assert models == [PRIMARY] * 3 + [DOWNGRADE] * 3, models


def test_each_model_group_stays_contiguous():
    # _drive_gemini's model-wide skip walks forward until the model changes, so a
    # group split in two would resurrect a model it had just decided to skip.
    for _ in range(5):
        models = [m for m, _k in _order(lg._ordered_runners(_chain(), now=0.0))]
        assert len(set(models)) == 2
        assert models.index(DOWNGRADE) == 3


def test_every_runner_survives_reordering():
    for _ in range(5):
        assert sorted(_order(lg._ordered_runners(_chain(), now=0.0))) == sorted(_order(_chain()))


# ── cooldowns ─────────────────────────────────────────────────────

def test_an_exhausted_key_sinks_to_the_back_of_its_group():
    lg._note_key_exhausted((PRIMARY, "key-b"), now=0.0)
    order = [k for m, k in _order(lg._ordered_runners(_chain(), now=1.0)) if m == PRIMARY]
    assert order[-1] == "key-b", order


def test_an_exhausted_key_is_deprioritized_not_dropped():
    # Trying a possibly-exhausted key still beats leaving Gemini for the fallback.
    for k in KEYS:
        lg._note_key_exhausted((PRIMARY, k), now=0.0)
    order = [k for m, k in _order(lg._ordered_runners(_chain(), now=1.0)) if m == PRIMARY]
    assert sorted(order) == sorted(KEYS)


def test_cooldown_is_scoped_to_one_model_not_the_whole_key():
    # Quota is per key AND per model: key-b being out on 3.5 says nothing about
    # key-b on the 2.5 downgrade rung.
    lg._note_key_exhausted((PRIMARY, "key-b"), now=0.0)
    order = _order(lg._ordered_runners(_chain(), now=1.0))
    assert [k for m, k in order if m == PRIMARY][-1] == "key-b"
    assert [k for m, k in order if m == DOWNGRADE] == KEYS


def test_cooldown_expires():
    lg._note_key_exhausted((PRIMARY, "key-a"), now=0.0)
    assert lg._cooling((PRIMARY, "key-a"), now=1.0)
    assert not lg._cooling((PRIMARY, "key-a"), now=901.0)


def test_zero_cooldown_disables_tracking(monkeypatch):
    monkeypatch.setattr(lg, "GEMINI_KEY_COOLDOWN_SECONDS", 0)
    lg._note_key_exhausted((PRIMARY, "key-a"), now=0.0)
    assert not lg._cooling((PRIMARY, "key-a"), now=1.0)


def test_a_success_clears_a_stale_cooldown():
    # Daily quota resets; a key that answers is live regardless of what it did before.
    lg._note_key_exhausted((PRIMARY, "key-a"), now=0.0)
    lg._note_key_ok((PRIMARY, "key-a"))
    assert not lg._cooling((PRIMARY, "key-a"), now=1.0)


# ── error classification ──────────────────────────────────────────

@pytest.mark.parametrize("message", [
    "429 RESOURCE_EXHAUSTED. Quota exceeded for quota metric 'Generate requests'",
    "401 UNAUTHENTICATED. API key not valid. Please pass a valid API key.",
    "403 PERMISSION_DENIED. The caller does not have permission",
])
def test_key_specific_failures_trigger_a_cooldown(message):
    assert lg._is_key_exhausted_error(RuntimeError(message))


@pytest.mark.parametrize("message", [
    "503 UNAVAILABLE. This model is currently experiencing high demand.",
    "504 DEADLINE_EXCEEDED. Deadline expired before operation could complete.",
    "Connection reset by peer",
])
def test_model_wide_and_transient_failures_do_not_cool_a_key(message):
    # Cooling a key for a fault that was never the key's would shrink capacity for
    # 15 minutes over a blip on the provider's side.
    assert not lg._is_key_exhausted_error(RuntimeError(message))


def test_model_wide_and_key_specific_are_disjoint():
    # _drive_gemini branches on model-wide FIRST, so an error matching both would
    # silently never reach the cooldown path. Keeping them disjoint keeps the
    # branch order from being load-bearing.
    for message in ("429 RESOURCE_EXHAUSTED", "401 UNAUTHENTICATED"):
        assert not lg._is_model_wide_error(RuntimeError(message))
    for message in ("503 UNAVAILABLE high demand", "404 NOT_FOUND"):
        assert not lg._is_key_exhausted_error(RuntimeError(message))


# ── logging must not leak secrets ─────────────────────────────────

def test_key_label_never_contains_the_key(monkeypatch):
    monkeypatch.setattr(lg, "GEMINI_API_KEYS", ["AIza-super-secret", "second"])
    label = lg._key_label("AIza-super-secret")
    assert label == "key1"
    assert "secret" not in label


def test_unknown_and_ambient_keys_get_a_label_too(monkeypatch):
    monkeypatch.setattr(lg, "GEMINI_API_KEYS", ["a"])
    assert lg._key_label("") == "env-default"
    assert lg._key_label("not-configured") == "key?"
