"""The admin dashboard's Watch link for lessons with no screen recording.

Lessons made over MCP or A2A are never opened in a browser, so there is no
session recording to replay. Their usage rows link to the shared lesson instead.
"""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone

import pytest

from backend import lesson_cache as lc

T0 = datetime(2026, 12, 5, 21, 40, tzinfo=timezone.utc)


class FakeCollection:
    def __init__(self, docs: list[dict]) -> None:
        self.docs = docs
        self.queries: list[dict] = []

    def find(self, query: dict, projection: dict | None = None):
        self.queries.append(query)

        def matches(doc: dict) -> bool:
            for key, cond in query.items():
                value = doc.get(key)
                if isinstance(cond, dict) and "$in" in cond:
                    if value not in cond["$in"]:
                        return False
                elif value != cond:
                    return False
            return True

        hits = [d for d in self.docs if matches(d)]

        class Cursor:
            async def to_list(self, length: int):
                return hits[:length]

        return Cursor()


def doc(lid: str, topic: str, *, minutes: int = 0, bucket: str = "*", source: str | None = None) -> dict:
    d = {"_id": lid, "topic_normalized": lc.normalize_topic(topic), "language": "english",
         "name_bucket": bucket, "created_at": (T0 + timedelta(minutes=minutes)).replace(tzinfo=None)}
    if source:
        d["source_request_id"] = source
    return d


def row(rid: str, topic: str, *, minutes: int = 0, made: bool = True, lesson_id: str = "") -> dict:
    return {"request_id": rid, "topic": topic, "language": "english",
            "created_at": T0 + timedelta(minutes=minutes), "made_lesson": made, "lesson_id": lesson_id}


@pytest.fixture
def cache(monkeypatch: pytest.MonkeyPatch):
    def install(docs: list[dict]) -> FakeCollection:
        col = FakeCollection(docs)
        monkeypatch.setattr(lc, "lesson_cache", col)
        monkeypatch.setattr(lc, "LESSON_CACHE_ENABLED", True)
        return col
    return install


def links(rows: list[dict]) -> dict[str, str]:
    return asyncio.run(lc.shared_lesson_ids(rows))


def test_a_lesson_names_the_request_that_made_it(cache) -> None:
    cache([doc("a" * 64, "why the sky is blue", source="r1"), doc("b" * 64, "why the sky is blue")])
    assert links([row("r1", "Why the sky is blue")]) == {"r1": "a" * 64}


def test_a_cache_hit_links_to_the_lesson_it_served(cache) -> None:
    cache([doc("c" * 64, "how do bees make honey")])
    assert links([row("r2", "how do bees make honey", lesson_id="c" * 64)]) == {"r2": "c" * 64}


def test_an_older_row_links_to_the_same_topic_stored_closest_in_time(cache) -> None:
    cache([doc("d" * 64, "why the sky is blue", minutes=-60), doc("e" * 64, "why the sky is blue", minutes=1)])
    assert links([row("r3", "why the sky is blue!")]) == {"r3": "e" * 64}


def test_private_lessons_and_rows_without_a_lesson_get_no_link(cache) -> None:
    cache([doc("f" * 64, "photosynthesis", bucket="ayesha", source="r4"),
           doc("1" * 64, "lightning", source="r5")])
    assert links([row("r4", "photosynthesis"), row("r5", "lightning", made=False)]) == {}


def test_a_failing_database_means_no_links_not_a_broken_dashboard(cache, monkeypatch) -> None:
    class Broken:
        def find(self, *a, **k):
            raise RuntimeError("database down")
    cache([])
    monkeypatch.setattr(lc, "lesson_cache", Broken())
    assert links([row("r6", "anything")]) == {}
