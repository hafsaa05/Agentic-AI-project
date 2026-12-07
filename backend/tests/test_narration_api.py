"""Narration endpoint tests: request guards, cache reuse, synthesis fallback.

Runs WITHOUT MongoDB — every DB-touching path is monkeypatched at the
lesson_cache / narration_store boundary.
"""

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend import narration_api
from backend.narration_store import audio_key

VALID_ID = "a" * 64
LESSON_DOC = {
    "lesson": {"steps": [{"narration": "Water evaporates from the ocean."}, {"narration": "Then it condenses."}]},
    "language": "english",
}
WAV = b"RIFF....WAVEfake"


@pytest.fixture()
def client():
    app = FastAPI()
    app.include_router(narration_api.router)
    return TestClient(app)


@pytest.fixture()
def wired(monkeypatch):
    """Patch the module's collaborators and record what each one was asked to do."""
    calls = {"synthesized": [], "stored": [], "audio": None, "usage_events": []}

    async def peek(_key):
        return LESSON_DOC

    async def get_audio(_key):
        return calls["audio"]

    async def synthesize(text, **_kwargs):
        calls["synthesized"].append(text)
        return WAV, {"input": 8, "output": 40, "total": 48, "cached": 0}

    async def put_audio(key, audio, **kwargs):
        calls["stored"].append((key, audio, kwargs))

    async def record_agent_run(request_id, agent, topic, language, usage, latency_ms, **kwargs):
        calls["usage_events"].append(
            {"request_id": request_id, "agent": agent, "topic": topic, "language": language, "usage": usage}
        )

    monkeypatch.setattr(narration_api, "peek_lesson", peek)
    monkeypatch.setattr(narration_api, "get_audio", get_audio)
    monkeypatch.setattr(narration_api, "synthesize", synthesize)
    monkeypatch.setattr(narration_api, "put_audio", put_audio)
    monkeypatch.setattr(narration_api, "record_agent_run", record_agent_run)
    monkeypatch.setattr(narration_api, "NARRATION_TTS_ENABLED", True)
    return calls


# ── request guards ────────────────────────────────────────────────

@pytest.mark.parametrize(
    "lesson_id",
    ["not-a-hash", "A" * 64, "a" * 63, "a" * 65, "../../etc/passwd", "a" * 32 + "!" * 32],
)
def test_malformed_lesson_id_is_rejected(client, wired, lesson_id):
    """The id is a sha256 of lesson params. Anything else never reaches the DB."""
    assert client.get(f"/api/narration/{lesson_id}/0").status_code in (400, 404)
    assert wired["synthesized"] == []


def test_unknown_lesson_is_not_found(client, monkeypatch, wired):
    async def missing(_key):
        return None

    monkeypatch.setattr(narration_api, "peek_lesson", missing)
    assert client.get(f"/api/narration/{VALID_ID}/0").status_code == 404
    assert wired["synthesized"] == []


@pytest.mark.parametrize("step", [2, 99])
def test_step_past_the_end_is_not_found(client, wired, step):
    assert client.get(f"/api/narration/{VALID_ID}/{step}").status_code == 404
    assert wired["synthesized"] == [], "an out-of-range step must never reach the TTS model"


def test_negative_step_is_rejected(client, wired):
    assert client.get(f"/api/narration/{VALID_ID}/-1").status_code in (400, 404)
    assert wired["synthesized"] == []


def test_step_without_narration_is_not_found(client, monkeypatch, wired):
    async def blank(_key):
        return {"lesson": {"steps": [{"narration": "   "}]}, "language": "english"}

    monkeypatch.setattr(narration_api, "peek_lesson", blank)
    assert client.get(f"/api/narration/{VALID_ID}/0").status_code == 404
    assert wired["synthesized"] == []


def test_disabled_feature_returns_not_found(client, monkeypatch, wired):
    monkeypatch.setattr(narration_api, "NARRATION_TTS_ENABLED", False)
    assert client.get(f"/api/narration/{VALID_ID}/0").status_code == 404
    assert wired["synthesized"] == []


# ── synthesis and reuse ───────────────────────────────────────────

def test_first_request_synthesizes_and_stores(client, wired):
    res = client.get(f"/api/narration/{VALID_ID}/0")

    assert res.status_code == 200
    assert res.content == WAV
    assert res.headers["content-type"].startswith("audio/wav")
    assert wired["synthesized"] == ["Water evaporates from the ocean."]
    assert len(wired["stored"]) == 1


def test_stored_audio_is_served_without_calling_the_model(client, wired):
    """The whole point: a line is paid for once, then replayed for free."""
    wired["audio"] = WAV
    res = client.get(f"/api/narration/{VALID_ID}/0")

    assert res.status_code == 200 and res.content == WAV
    assert wired["synthesized"] == []
    assert wired["stored"] == []


def test_the_requested_step_is_the_line_that_gets_spoken(client, wired):
    client.get(f"/api/narration/{VALID_ID}/1")
    assert wired["synthesized"] == ["Then it condenses."]


def test_response_is_marked_immutable_so_the_browser_keeps_it(client, wired):
    """Audio for a step never changes — letting the browser cache it removes the
    network round trip entirely on replay."""
    cache_control = client.get(f"/api/narration/{VALID_ID}/0").headers["cache-control"]
    assert "immutable" in cache_control and "max-age=" in cache_control


def test_synthesis_failure_reports_retryable_so_the_board_can_fall_back(client, monkeypatch, wired):
    """503, not 500: the board should fall back to the Live narration agent
    rather than play silence, and a retry may well succeed."""
    async def failed(_text, **_kwargs):
        return None, None

    monkeypatch.setattr(narration_api, "synthesize", failed)
    assert client.get(f"/api/narration/{VALID_ID}/0").status_code == 503
    assert wired["stored"] == [], "a failed synthesis must not be cached"
    assert wired["usage_events"] == [], "nothing was actually billed — nothing to record"


# ── usage tracking ─────────────────────────────────────────────────
#
# Narration was the one agent in the pipeline whose token cost never reached the
# admin dashboard — synthesize() discarded usage_metadata and nothing called
# record_agent_run. These pin down the fix.

def test_first_synthesis_records_a_usage_event(client, wired):
    client.get(f"/api/narration/{VALID_ID}/0")

    assert len(wired["usage_events"]) == 1
    event = wired["usage_events"][0]
    assert event["agent"] == "narration"
    assert event["topic"] == LESSON_DOC.get("topic", "")
    assert event["language"] == "english"
    assert event["usage"] == {"input": 8, "output": 40, "total": 48, "cached": 0}


def test_cached_audio_records_no_usage_event(client, wired):
    """The whole point of the audio cache: a replay is a DB read, not a model
    call — so it must not appear as a second billable event."""
    wired["audio"] = WAV
    client.get(f"/api/narration/{VALID_ID}/0")

    assert wired["usage_events"] == []


def test_steps_share_one_request_id_so_the_dashboard_shows_one_session(client, wired):
    """A fresh id per step made every spoken line its own "session" row on the
    admin dashboard and counted it as a lesson asked."""
    client.get(f"/api/narration/{VALID_ID}/0")
    client.get(f"/api/narration/{VALID_ID}/1")

    ids = [e["request_id"] for e in wired["usage_events"]]
    assert ids == [f"narration:{VALID_ID}"] * 2


def test_learner_request_id_is_used_when_sent(client, wired):
    rid = "0b7c6a4e-2f1d-4c3b-9a8e-5d6f7a8b9c0d"
    client.get(f"/api/narration/{VALID_ID}/0?rid={rid}")
    client.get(f"/api/narration/{VALID_ID}/1?rid={rid}")

    assert [e["request_id"] for e in wired["usage_events"]] == [rid, rid]


@pytest.mark.parametrize("rid", ["not-a-uuid", "x" * 500, "$where"])
def test_malformed_request_id_falls_back_to_the_lesson(client, wired, rid):
    assert client.get(f"/api/narration/{VALID_ID}/0", params={"rid": rid}).status_code == 200
    assert wired["usage_events"][0]["request_id"] == f"narration:{VALID_ID}"


# ── the {{name}} placeholder never reaches the TTS model ──────────
#
# The lesson STORED in the cache is the depersonalized one — the learner's name
# swapped for a placeholder so one entry can serve everybody. This endpoint reads
# that stored copy, so without stripping, the tutor reads "{{name}}" out loud.

@pytest.fixture()
def placeholder_lesson(monkeypatch):
    async def peek(_key):
        return {
            "lesson": {"steps": [
                {"narration": "Great work, {{name}}! Water evaporates."},
                {"narration": "{{name}}, now look at the diagram."},
            ]},
            "language": "english",
        }

    monkeypatch.setattr(narration_api, "peek_lesson", peek)


@pytest.mark.parametrize("step,expected", [
    (0, "Great work! Water evaporates."),
    (1, "Now look at the diagram."),
])
def test_name_placeholder_is_stripped_before_synthesis(client, wired, placeholder_lesson, step, expected):
    assert client.get(f"/api/narration/{VALID_ID}/{step}").status_code == 200
    assert wired["synthesized"] == [expected]
    assert "{{name}}" not in wired["synthesized"][0]


def test_step_that_is_only_a_placeholder_is_not_found(client, monkeypatch, wired):
    """Stripping can empty a narration. That is a 404, not an empty TTS request."""
    async def only_name(_key):
        return {"lesson": {"steps": [{"narration": "{{name}}"}]}, "language": "english"}

    monkeypatch.setattr(narration_api, "peek_lesson", only_name)
    assert client.get(f"/api/narration/{VALID_ID}/0").status_code == 404
    assert wired["synthesized"] == []


def test_audio_key_is_shared_across_learners():
    """The cache key must not depend on who is listening.

    This is the property that makes narration free on replay: every learner
    taking the same lesson hits the same stored clip. Substituting the real name
    instead of stripping it would give each learner a private key and a private
    synthesis bill.
    """
    from backend.lesson_cache import depersonalize, strip_name_placeholder

    raw = "Great work, {name}! Water evaporates."
    keys = set()
    for learner in ("Zainab", "Ahmed", "Priya"):
        stored = depersonalize(
            {"steps": [{"narration": raw.format(name=learner)}]}, learner
        )
        spoken = strip_name_placeholder(stored["steps"][0]["narration"])
        assert learner not in spoken
        keys.add(audio_key(spoken, "Kore", "gemini-2.5-flash-preview-tts", "english"))

    assert len(keys) == 1, f"one clip should serve every learner, got {len(keys)} keys"


def test_mcp_client_lessons_never_reach_the_tts_model(client, monkeypatch, wired):
    """A lesson an MCP client's own model wrote must not spend this app's TTS quota:
    404 makes the board read it with the browser's free voice instead."""
    async def mcp_doc(_key):
        return {**LESSON_DOC, "author": "mcp-client"}

    monkeypatch.setattr(narration_api, "peek_lesson", mcp_doc)
    response = client.get(f"/api/narration/{VALID_ID}/0")
    assert response.status_code == 404
    assert wired["synthesized"] == [] and wired["stored"] == []
