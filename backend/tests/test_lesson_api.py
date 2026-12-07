"""Test public cached lesson reads without a database or generation."""

from __future__ import annotations

import copy
from collections.abc import Iterator

import pytest
from bson import ObjectId
from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend import lesson_api


LESSON_ID = "a" * 64
LESSON = {
    "title": "Water cycle",
    "steps": [{"narration": "Look, {{name}}, water evaporates.", "draws": [], "scene": 0, "scene_title": "Water"}],
    "scene_count": 1,
    "quizzes": [],
    "include_quiz": False,
    "dsl_version": 2,
}


@pytest.fixture()
def client() -> Iterator[TestClient]:
    app = FastAPI()
    app.include_router(lesson_api.router)
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture()
def document(monkeypatch: pytest.MonkeyPatch) -> dict:
    doc = {
        "_id": ObjectId(),
        "lesson": copy.deepcopy(LESSON),
        "name_bucket": "*",
        "topic": "Water cycle",
        "age_group": "11-13",
        "difficulty": "beginner",
        "language": "urdu",
        "length": "short",
        "include_quiz": False,
        "learner_name": "Private name",
        "email": "private@example.test",
        "request_id": "original-request",
    }

    async def peek(key: str) -> dict:
        assert key == LESSON_ID
        return doc

    monkeypatch.setattr(lesson_api, "peek_lesson", peek)
    return doc


def test_shared_lesson_uses_generation_payload_and_safe_metadata(client: TestClient, document: dict) -> None:
    response = client.get(f"/api/lesson/{LESSON_ID}")
    assert response.status_code == 200
    expected = copy.deepcopy(LESSON)
    expected["steps"][0]["narration"] = "Look, water evaporates."
    assert response.json() == {
        **expected,
        "lesson_id": LESSON_ID,
        "from_cache": True,
        "meta": {
            "topic": "Water cycle",
            "age_group": "11-13",
            "difficulty": "beginner",
            "language": "urdu",
            "length": "short",
        },
    }
    assert response.headers["cache-control"] == "public, max-age=300"
    assert document["lesson"] == LESSON


def test_missing_lesson_is_not_found(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    async def missing(key: str) -> None:
        return None

    monkeypatch.setattr(lesson_api, "peek_lesson", missing)
    response = client.get(f"/api/lesson/{LESSON_ID}")
    assert response.status_code == 404
    assert response.json() == {"detail": "Lesson not found"}


@pytest.mark.parametrize("lesson_id", ["abc", "G" * 64, "../x", "a" * 65, "a" * 64 + "%0A"])
def test_bad_ids_never_read_cache(client: TestClient, monkeypatch: pytest.MonkeyPatch, lesson_id: str) -> None:
    async def unexpected(key: str) -> None:
        pytest.fail("Malformed ids must not read the cache")

    monkeypatch.setattr(lesson_api, "peek_lesson", unexpected)
    response = client.get(f"/api/lesson/{lesson_id}")
    assert response.status_code == 404
    if lesson_id != "../x":
        assert response.json() == {"detail": "Lesson not found"}


@pytest.mark.parametrize("bucket", ["learner", "ali", "", None])
def test_private_or_unclassified_lessons_are_not_found(client: TestClient, document: dict, bucket: str | None) -> None:
    if bucket is None:
        document.pop("name_bucket")
    else:
        document["name_bucket"] = bucket
    response = client.get(f"/api/lesson/{LESSON_ID}")
    assert response.status_code == 404
    assert response.json() == {"detail": "Lesson not found"}
    assert "cache-control" not in response.headers


def test_mongo_ids_and_unrelated_lesson_fields_are_removed(client: TestClient, document: dict) -> None:
    document["lesson"]["_id"] = ObjectId()
    document["lesson"]["steps"][0]["_id"] = ObjectId()
    document["lesson"]["learner_name"] = "Private name"
    document["lesson"]["request_id"] = "original-request"
    response = client.get(f"/api/lesson/{LESSON_ID}")
    assert response.status_code == 200
    assert '"_id"' not in response.text
    assert "Private name" not in response.text
    assert "original-request" not in response.text


def test_absent_metadata_is_not_invented(client: TestClient, document: dict) -> None:
    for key in ("topic", "age_group", "difficulty", "language", "length"):
        document.pop(key)
    response = client.get(f"/api/lesson/{LESSON_ID}")
    assert response.status_code == 200
    assert response.json()["meta"] == {}


@pytest.mark.parametrize("lesson", [None, "invalid"])
def test_invalid_cache_payload_is_not_found(client: TestClient, document: dict, lesson: object) -> None:
    document["lesson"] = lesson
    response = client.get(f"/api/lesson/{LESSON_ID}")
    assert response.status_code == 404
    assert response.json() == {"detail": "Lesson not found"}


def test_mcp_client_author_is_exposed_so_the_board_plays_it_for_free(
    client: TestClient, document: dict,
) -> None:
    document["author"] = "mcp-client"
    response = client.get(f"/api/lesson/{LESSON_ID}")
    assert response.status_code == 200
    assert response.json()["meta"]["author"] == "mcp-client"
