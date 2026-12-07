"""The admin log of MCP submissions: every client lesson, quiz and figure check
is recorded whatever became of it, the tool call never waits on a dead database,
and the admin endpoints list, open and review entries.

The conftest `mcp_log` fixture keeps the log in memory; no test touches MongoDB.
"""

# ruff: noqa: F811 - `no_ai_credits` is a fixture imported from test_mcp_authoring and taken by name
from __future__ import annotations

import asyncio
import copy
from datetime import datetime, timezone
from typing import Any

import pytest
from fastapi.testclient import TestClient
from mcp.client import Client
from mcp.server.mcpserver import MCPServer

from backend import admin_auth, mcp_lessons, mcp_submissions
from backend.mcp_access import Caller
from backend.tests.test_mcp_authoring import LESSON, PUMP, _with_quiz, no_ai_credits  # noqa: F401 - fixture

ADMIN_PASSWORD = "test-admin-password"


@pytest.fixture()
def server() -> MCPServer:
    server = MCPServer("t")
    mcp_lessons.register(server)
    return server


def _only(rows: list[dict], tool: str) -> dict:
    (row,) = [r for r in rows if r["tool"] == tool]
    return row


# ── Every outcome is logged ───────────────────────────────────────────


@pytest.mark.asyncio
async def test_a_stored_lesson_is_logged_with_its_client_and_both_copies(
        server: MCPServer, no_ai_credits: dict, mcp_log: list[dict]) -> None:
    async with Client(server) as client:
        done = (await client.call_tool("submit_lesson", {"topic": "bubble sort", "lesson": LESSON})).structured_content
    row = _only(mcp_log, "submit_lesson")
    assert row["outcome"] == "stored" and row["lesson_id"] == done["lesson_id"]
    assert row["client"]["name"]                       # the name the MCP client announced
    assert row["submitted"]["title"] == "Bubble Sort" and row["lesson"]["steps"]
    assert row["settings"]["length"] == "short" and row["steps"] == len(row["lesson"]["steps"])
    assert row["transport"] == "stdio" and isinstance(row["created_at"], datetime)


@pytest.mark.asyncio
async def test_a_rejected_lesson_is_logged_with_the_error_and_still_rejected(
        server: MCPServer, no_ai_credits: dict, mcp_log: list[dict]) -> None:
    bad = {"title": "Nothing here"}
    async with Client(server) as client:
        result = await client.call_tool("submit_lesson", {"topic": "bubble sort", "lesson": bad})
    assert result.is_error and "rejected" in result.content[0].text
    row = _only(mcp_log, "submit_lesson")
    assert row["outcome"] == "rejected" and "scenes" in row["error"]
    assert row["submitted"] == bad and not no_ai_credits


@pytest.mark.asyncio
async def test_an_anonymous_lesson_is_logged_without_an_ip(
        server: MCPServer, no_ai_credits: dict, mcp_log: list[dict], monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(mcp_lessons, "caller_from", lambda _ctx: Caller("http", "anonymous", False, "ip:203.0.113.9"))
    async with Client(server) as client:
        await client.call_tool("submit_lesson", {"topic": "bubble sort", "lesson": LESSON})
    row = _only(mcp_log, "submit_lesson")
    assert row["outcome"] == "anonymous" and row["user"] == "anonymous" and row["lesson"]["steps"]
    assert "203.0.113.9" not in repr(row)


@pytest.mark.asyncio
async def test_kept_and_replaced_submits_are_told_apart(
        server: MCPServer, no_ai_credits: dict, mcp_log: list[dict]) -> None:
    second = {**copy.deepcopy(LESSON), "title": "Bubble Sort, again"}
    async with Client(server) as client:
        await client.call_tool("submit_lesson", {"topic": "bubble sort", "lesson": LESSON})
        await client.call_tool("submit_lesson", {"topic": "bubble sort", "lesson": second})
        await client.call_tool("submit_lesson", {"topic": "bubble sort", "lesson": second, "replace": True})
    assert [r["outcome"] for r in mcp_log] == ["stored", "kept", "replaced"]
    assert mcp_log[1]["submitted"]["title"] == "Bubble Sort, again"   # the losing version is still visible


@pytest.mark.asyncio
async def test_the_logged_submission_keeps_the_figures_and_quizzes_the_client_sent(
        server: MCPServer, no_ai_credits: dict, mcp_log: list[dict]) -> None:
    figures = [{"tool": "sort", "args": {"algorithm": "bubble", "values": [5, 1, 4, 2]}, "step": 1}]
    sent = {**_with_quiz([0, 1]), "figures": figures}
    quizzes = copy.deepcopy(sent["quizzes"])
    async with Client(server) as client:
        done = await client.call_tool("submit_lesson", {"topic": "bubble sort", "lesson": sent, "include_quiz": True})
    assert not done.is_error
    row = _only(mcp_log, "submit_lesson")
    assert row["figures_sent"] == 1 and row["diagrams"] >= 1
    assert row["submitted"]["figures"] == figures and row["submitted"]["quizzes"] == quizzes


@pytest.mark.asyncio
async def test_figure_checks_and_quizzes_are_logged(
        server: MCPServer, no_ai_credits: dict, mcp_log: list[dict]) -> None:
    question = {"question": "Which pass moves the largest value last?", "options":
                {"A": "The first", "B": "The second", "C": "The last", "D": "None"},
                "answer": "A", "explanation": "One pass carries the largest value to the end."}
    async with Client(server) as client:
        await client.call_tool("check_figure", {"spec": copy.deepcopy(PUMP), "subject": "hand pump"})
        await client.call_tool("check_figure", {"spec": {"name": "x", "shapes": []}, "subject": "x"})
        await client.call_tool("submit_quiz", {"topic": "bubble sort", "questions": [question]})
    checks = [r for r in mcp_log if r["tool"] == "check_figure"]
    assert [c["outcome"] for c in checks] == ["usable", "unusable"]
    assert checks[0]["subject"] == "hand pump" and checks[0]["spec"]["shapes"]
    assert checks[1]["problems"]
    quiz = _only(mcp_log, "submit_quiz")
    assert quiz["outcome"] == "ready" and quiz["accepted"] == 1 and quiz["questions"] == [question]


@pytest.mark.asyncio
async def test_a_hung_database_does_not_hold_up_the_tool(
        server: MCPServer, no_ai_credits: dict, monkeypatch: pytest.MonkeyPatch) -> None:
    import time

    async def hang(_entry: dict) -> None:
        await asyncio.sleep(30)

    monkeypatch.setattr(mcp_submissions, "_insert", hang)
    monkeypatch.setattr(mcp_submissions, "WRITE_TIMEOUT_SECONDS", 0.2)
    started = time.monotonic()
    async with Client(server) as client:
        result = await client.call_tool("submit_lesson", {"topic": "bubble sort", "lesson": LESSON})
    assert not result.is_error and result.structured_content["stored"] is True
    assert time.monotonic() - started < 5


@pytest.mark.asyncio
async def test_a_failing_database_does_not_fail_the_tool(
        server: MCPServer, no_ai_credits: dict, monkeypatch: pytest.MonkeyPatch) -> None:
    async def boom(_entry: dict) -> None:
        raise ConnectionError("db down")

    monkeypatch.setattr(mcp_submissions, "_insert", boom)
    async with Client(server) as client:
        result = await client.call_tool("submit_lesson", {"topic": "bubble sort", "lesson": LESSON})
    assert not result.is_error


def test_a_huge_field_is_dropped_and_flagged_not_stored() -> None:
    entry = mcp_submissions.build_entry("submit_lesson", "stored", lesson={"x": "y" * 500_000},
                                        submitted={"title": "t"}, notes=["n" * 2000] * 100)
    assert entry["lesson"] is None and entry["dropped"] == ["lesson"]
    assert entry["submitted"] == {"title": "t"}
    assert len(entry["notes"]) == mcp_submissions.MAX_NOTES and len(entry["notes"][0]) == 500


def test_summarize_groups_outcomes_clients_and_problems() -> None:
    rows = [
        {"tool": "submit_lesson", "outcome": "stored", "client": {"name": "claude-code"},
         "notes": ["Unknown glyph: foo", "Unknown glyph: bar"]},
        {"tool": "submit_lesson", "outcome": "rejected", "client": {}, "error": "lesson rejected: no scenes"},
        {"tool": "check_figure", "outcome": "unusable", "client": {"name": "claude-code"}, "problems": ["too bare"]},
    ]
    s = mcp_submissions.summarize(rows)
    assert s["outcomes"] == {"submit_lesson:stored": 1, "submit_lesson:rejected": 1, "check_figure:unusable": 1}
    assert s["clients"][0] == {"client": "claude-code", "calls": 2}
    assert s["top_problems"][0] == {"text": "Unknown glyph", "count": 2}


# ── The store against a fake collection ───────────────────────────────


class _Cursor:
    def __init__(self, docs: list[dict]) -> None:
        self.docs = docs

    def sort(self, key: str, direction: int) -> _Cursor:
        self.docs.sort(key=lambda d: d[key], reverse=direction < 0)
        return self

    def limit(self, n: int) -> _Cursor:
        self.docs = self.docs[:n]
        return self

    def __aiter__(self):
        async def gen():
            for d in self.docs:
                yield d
        return gen()


class _FakeCollection:
    def __init__(self) -> None:
        self.docs: list[dict] = []

    async def insert_one(self, doc: dict) -> None:
        self.docs.append(copy.deepcopy(doc))

    @staticmethod
    def _project(doc: dict, projection: dict | None) -> dict:
        if projection and any(v for k, v in projection.items() if k != "_id"):
            return {k: v for k, v in doc.items() if projection.get(k)}       # inclusion projection
        return {k: v for k, v in doc.items() if not projection or projection.get(k, 1)}

    def _match(self, doc: dict, query: dict) -> bool:
        for key, want in query.items():
            if isinstance(want, dict) and "$gte" in want:
                if doc.get(key) < want["$gte"]:
                    return False
            elif isinstance(want, dict) and "$ne" in want:
                if doc.get(key) == want["$ne"]:
                    return False
            elif doc.get(key) != want:
                return False
        return True

    def find(self, query: dict, projection: dict | None = None) -> _Cursor:
        return _Cursor([self._project(copy.deepcopy(d), projection) for d in self.docs if self._match(d, query)])

    async def find_one(self, query: dict, projection: dict | None = None) -> dict | None:
        for d in self.docs:
            if self._match(d, query):
                return self._project(copy.deepcopy(d), projection)
        return None

    async def update_one(self, query: dict, update: dict) -> Any:
        class R:
            matched_count = 0
        r = R()
        for d in self.docs:
            if self._match(d, query):
                d.update(update["$set"])
                r.matched_count = 1
                break
        return r


@pytest.fixture()
def fake_db(monkeypatch: pytest.MonkeyPatch) -> _FakeCollection:
    col = _FakeCollection()
    monkeypatch.setattr(mcp_submissions, "_collection", lambda: col)

    async def insert(entry: dict) -> None:
        await col.insert_one(entry)

    monkeypatch.setattr(mcp_submissions, "_insert", insert)
    return col


@pytest.fixture()
def admin(monkeypatch: pytest.MonkeyPatch) -> TestClient:
    from backend import main

    monkeypatch.setattr(admin_auth, "ADMIN_PASSWORD", ADMIN_PASSWORD)
    return TestClient(main.app)


def _seed(col: _FakeCollection) -> list[str]:
    ids = []
    for outcome in ("stored", "rejected"):
        entry = mcp_submissions.build_entry("submit_lesson", outcome, topic="bubble sort",
                                            submitted={"title": "t"}, lesson={"steps": [1]},
                                            notes=["Unknown glyph: x"])
        col.docs.append(entry)
        ids.append(entry["entry_id"])
    return ids


def test_admin_endpoints_need_the_admin(admin: TestClient, fake_db: _FakeCollection) -> None:
    (one, _) = _seed(fake_db)
    assert admin.get("/api/admin/mcp").status_code == 401
    assert admin.get(f"/api/admin/mcp/{one}").status_code == 401
    assert admin.post(f"/api/admin/mcp/{one}/review", json={"verdict": "good"}).status_code == 401


def test_admin_lists_light_rows_and_opens_one_in_full(admin: TestClient, fake_db: _FakeCollection) -> None:
    one, two = _seed(fake_db)
    auth = {"Authorization": f"Bearer {ADMIN_PASSWORD}"}
    listing = admin.get("/api/admin/mcp?days=7", headers=auth).json()
    assert {e["entry_id"] for e in listing["entries"]} == {one, two}
    assert all("lesson" not in e and "submitted" not in e for e in listing["entries"])
    assert listing["outcomes"] == {"submit_lesson:stored": 1, "submit_lesson:rejected": 1}
    full = admin.get(f"/api/admin/mcp/{two}", headers=auth).json()
    assert full["submitted"] == {"title": "t"} and full["outcome"] == "rejected"
    assert admin.get("/api/admin/mcp/nope", headers=auth).status_code == 404


def test_admin_reviews_an_entry(admin: TestClient, fake_db: _FakeCollection) -> None:
    one, _ = _seed(fake_db)
    auth = {"Authorization": f"Bearer {ADMIN_PASSWORD}"}
    ok = admin.post(f"/api/admin/mcp/{one}/review", headers=auth, json={"verdict": "needs_work", "note": "bare"})
    assert ok.status_code == 200
    full = admin.get(f"/api/admin/mcp/{one}", headers=auth).json()
    assert full["review"]["verdict"] == "needs_work" and full["review"]["note"] == "bare"
    assert admin.post(f"/api/admin/mcp/{one}/review", headers=auth, json={"verdict": "meh"}).status_code == 422
    assert admin.post("/api/admin/mcp/nope/review", headers=auth, json={"verdict": "good"}).status_code == 404


def test_old_entries_fall_out_of_the_window(admin: TestClient, fake_db: _FakeCollection) -> None:
    _seed(fake_db)
    fake_db.docs[0]["created_at"] = datetime(2020, 1, 1, tzinfo=timezone.utc)
    auth = {"Authorization": f"Bearer {ADMIN_PASSWORD}"}
    assert len(admin.get("/api/admin/mcp?days=30", headers=auth).json()["entries"]) == 1


def test_times_come_back_with_a_utc_offset(admin: TestClient, fake_db: _FakeCollection) -> None:
    # Mongo returns naive datetimes; without an offset the browser reads them as local time.
    one, _ = _seed(fake_db)
    for doc in fake_db.docs:
        doc["created_at"] = doc["created_at"].replace(tzinfo=None)
    auth = {"Authorization": f"Bearer {ADMIN_PASSWORD}"}
    listing = admin.get("/api/admin/mcp", headers=auth).json()
    assert all(e["created_at"].endswith("+00:00") for e in listing["entries"])
    assert admin.get(f"/api/admin/mcp/{one}", headers=auth).json()["created_at"].endswith("+00:00")


# ── Moving pictures are counted, logged and asked for ────────────────


@pytest.mark.asyncio
async def test_submit_reports_moving_pictures_and_asks_for_more_below_the_floor(
        server: MCPServer, no_ai_credits: dict, mcp_log: list[dict]) -> None:
    async with Client(server) as client:
        short = (await client.call_tool("submit_lesson", {"topic": "bubble sort", "lesson": LESSON})).structured_content
        full = (await client.call_tool("submit_lesson", {
            "topic": "bubble sort", "lesson": LESSON, "length": "detailed"})).structured_content
    # A one-scene-sized floor is met; a detailed lesson with one picture is told what to do.
    assert short["picture_floor"] == 1 and short["moving_pictures"] >= 1
    assert not any("moving picture" in n for n in short["notes"])
    assert full["picture_floor"] == 3 and full["moving_pictures"] < 3
    assert any("moving picture" in n and "replace=true" in n for n in full["notes"])
    rows = [r for r in mcp_log if r["tool"] == "submit_lesson"]
    assert all(isinstance(r["moving_pictures"], int) for r in rows)


def test_brief_asks_for_the_lengths_moving_pictures() -> None:
    from backend import mcp_authoring

    def text(length: str) -> str:
        req = mcp_authoring.normalize_request("how a vaccine works", "18", "beginner", length, "english")
        return mcp_authoring.lesson_brief(req, False, False)["instructions"]

    assert "needs AT LEAST 4 of them" in text("max")
    assert "needs AT LEAST 3 of them" in text("detailed")
    assert "needs AT LEAST 1 of them" in text("micro")
    assert "{floor}" not in text("max")
