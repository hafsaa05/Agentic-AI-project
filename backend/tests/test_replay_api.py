"""Session-replay API tests: pure audio-assembly logic + endpoint guards.

Runs WITHOUT MongoDB — DB-touching paths are monkeypatched at the
replay_store boundary, and auth-gate tests fail before any DB call.
"""

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from slowapi.errors import RateLimitExceeded

import backend.admin_auth as admin_auth
from backend import replay_api, replay_store
from backend.auth import create_token
from backend.middleware.rate_limiter import limiter, rate_limit_exceeded_handler
from backend.replay_store import longest_contiguous_prefix

admin_auth.ADMIN_PASSWORD = "test-admin-password"
ADMIN_BEARER = {"Authorization": f"Bearer {admin_auth.ADMIN_PASSWORD}"}
LESSON = {"steps": [{"narration": "hi", "scene": 0, "scene_title": "Intro", "draws": []}]}


def make_client() -> TestClient:
    app = FastAPI()
    app.state.limiter = limiter
    app.add_exception_handler(RateLimitExceeded, rate_limit_exceeded_handler)
    app.include_router(replay_api.router)
    return TestClient(app)


@pytest.fixture()
def client():
    return make_client()


# ── longest_contiguous_prefix (lost-chunk safety) ─────────────────

def test_prefix_empty():
    assert longest_contiguous_prefix([]) == b""


def test_prefix_full_sequence():
    assert longest_contiguous_prefix([(0, b"a"), (1, b"b"), (2, b"c")]) == b"abc"


def test_prefix_stops_at_gap():
    assert longest_contiguous_prefix([(0, b"a"), (2, b"c")]) == b"a"


def test_prefix_requires_seq_zero():
    assert longest_contiguous_prefix([(1, b"b"), (2, b"c")]) == b""


def test_prefix_sorts_input():
    assert longest_contiguous_prefix([(2, b"c"), (0, b"a"), (1, b"b")]) == b"abc"


# ── Admin auth gates (fail before any DB access) ──────────────────

def test_admin_list_requires_auth(client):
    assert client.get("/api/admin/replays").status_code == 401


def test_admin_get_requires_auth(client):
    assert client.get("/api/admin/replay/some-id").status_code == 401


def test_admin_audio_requires_auth(client):
    assert client.get("/api/admin/replay/some-id/audio").status_code == 401


def test_admin_rejects_garbage_token(client):
    res = client.get("/api/admin/replays", headers={"Authorization": "Bearer nonsense"})
    assert res.status_code == 401


def test_admin_rejects_non_allowlisted_email(client, monkeypatch):
    monkeypatch.setattr(admin_auth, "ADMIN_EMAILS", {"someone-else@example.com"})
    token = create_token("uid1", "Not Admin", "intruder@example.com")
    res = client.get("/api/admin/replays", headers={"Authorization": f"Bearer {token}"})
    assert res.status_code == 403


# ── Write-endpoint validation (rejected before any DB access) ─────

def test_start_rejects_lesson_without_steps(client):
    body = {"recording_id": "session-1-a1", "session_id": "session-1", "lesson": {}}
    assert client.post("/api/replay/start", json=body).status_code == 413


def test_chunk_rejects_out_of_range_seq(client):
    res = client.post("/api/replay/chunk?recording_id=r&seq=99999", content=b"x")
    assert res.status_code == 413


def test_chunk_rejects_oversize_body(client, monkeypatch):
    monkeypatch.setattr(replay_store, "MAX_CHUNK_BYTES", 4)
    res = client.post("/api/replay/chunk?recording_id=r&seq=0", content=b"12345")
    assert res.status_code == 413


def test_chunk_rejects_empty_body(client):
    res = client.post("/api/replay/chunk?recording_id=r&seq=0", content=b"")
    assert res.status_code == 400


def test_events_rejects_oversize_batch(client):
    body = {"recording_id": "session-1-a1", "events": [{"t": 0, "type": "x"}] * 501}
    assert client.post("/api/replay/events", json=body).status_code == 413


def test_events_empty_batch_is_ok_without_db(client):
    body = {"recording_id": "session-1-a1", "events": []}
    assert client.post("/api/replay/events", json=body).status_code == 200


# ── Happy paths with the store boundary faked ─────────────────────

def test_start_ok(client, monkeypatch):
    captured = {}

    async def fake_create(meta):
        captured.update(meta)
        return True

    monkeypatch.setattr(replay_store, "create_recording", fake_create)
    body = {
        "recording_id": "session-9-a1",
        "session_id": "session-9",
        "topic": "Photosynthesis",
        "mime": "audio/webm;codecs=opus",
        "lesson": LESSON,
    }
    res = client.post("/api/replay/start", json=body)
    assert res.status_code == 200
    assert res.json() == {"status": "recording"}
    assert captured["recording_id"] == "session-9-a1"
    assert captured["lesson"] == LESSON


def test_chunk_ok_and_unknown_recording(client, monkeypatch):
    async def fake_save(recording_id, seq, data):
        return "ok" if recording_id == "known" else "missing"

    monkeypatch.setattr(replay_store, "save_chunk", fake_save)
    assert client.post("/api/replay/chunk?recording_id=known&seq=0", content=b"x").status_code == 200
    assert client.post("/api/replay/chunk?recording_id=nope&seq=0", content=b"x").status_code == 404


def test_events_and_finalize(client, monkeypatch):
    async def fake_append(recording_id, events):
        return recording_id == "session-known-a1"

    async def fake_finalize(recording_id, duration, reason):
        return recording_id == "session-known-a1"

    monkeypatch.setattr(replay_store, "append_events", fake_append)
    monkeypatch.setattr(replay_store, "finalize", fake_finalize)

    ok = {"recording_id": "session-known-a1", "events": [{"t": 1.5, "wt": 1, "type": "step", "data": {"step": 0}}]}
    assert client.post("/api/replay/events", json=ok).status_code == 200
    missing = {"recording_id": "session-x-a9", "events": [{"t": 1, "type": "step"}]}
    assert client.post("/api/replay/events", json=missing).status_code == 404

    assert client.post("/api/replay/finalize", json={"recording_id": "session-known-a1", "duration": 12.5}).status_code == 200
    assert client.post("/api/replay/finalize", json={"recording_id": "session-x-a9"}).status_code == 404


def test_admin_list_ok(client, monkeypatch):
    async def fake_list(days):
        # No session_id → the chat_history quiz-score join is skipped (no DB).
        return {
            "recordings": [{"recording_id": "r1", "session_id": "", "topic": "Osmosis", "status": "ready"}],
            "storage_total_bytes": 1234,
        }

    monkeypatch.setattr(replay_store, "list_recordings", fake_list)
    res = client.get("/api/admin/replays?days=30", headers=ADMIN_BEARER)
    assert res.status_code == 200
    data = res.json()
    assert data["storage_total_bytes"] == 1234
    assert data["recordings"][0]["recording_id"] == "r1"
    assert data["recordings"][0]["quiz_score"] is None


def test_admin_get_and_audio(client, monkeypatch):
    async def fake_get(recording_id, include_heavy=False):
        if recording_id != "r1":
            return None
        return {"recording_id": "r1", "lesson": LESSON, "events": [], "status": "ready"}

    async def fake_audio(recording_id):
        return (b"WEBMDATA", "audio/webm;codecs=opus") if recording_id == "r1" else None

    monkeypatch.setattr(replay_store, "get_recording", fake_get)
    monkeypatch.setattr(replay_store, "get_audio", fake_audio)

    res = client.get("/api/admin/replay/r1", headers=ADMIN_BEARER)
    assert res.status_code == 200
    assert res.json()["lesson"] == LESSON
    assert client.get("/api/admin/replay/nope", headers=ADMIN_BEARER).status_code == 404

    audio = client.get("/api/admin/replay/r1/audio", headers=ADMIN_BEARER)
    assert audio.status_code == 200
    assert audio.content == b"WEBMDATA"
    assert audio.headers["content-type"].startswith("audio/webm")
    assert client.get("/api/admin/replay/nope/audio", headers=ADMIN_BEARER).status_code == 404
