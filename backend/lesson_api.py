"""Serve shared cached lessons for board links without generating a lesson.

The lesson payload stays flat, matching a generation cache hit. The cache stores
request metadata beside the lesson; only topic, age_group, difficulty, language
and length are exposed under meta to avoid overwriting lesson fields. Private
name buckets, original request identifiers and database internals are not public.
"""

from __future__ import annotations

import logging
import re
from typing import Any

from fastapi import APIRouter, HTTPException, Response

from backend.lesson_cache import peek_lesson, personalize

logger = logging.getLogger(__name__)

router = APIRouter()

_LESSON_ID = re.compile(r"^[0-9a-f]{64}$")
_LESSON_FIELDS = ("title", "steps", "scene_count", "quizzes", "include_quiz", "dsl_version")
_META_FIELDS = ("topic", "age_group", "difficulty", "language", "length", "author")


def _without_ids(value: Any) -> Any:
    """Remove database identifiers without changing cached content in place."""
    if isinstance(value, dict):
        return {key: _without_ids(item) for key, item in value.items() if key != "_id"}
    if isinstance(value, list):
        return [_without_ids(item) for item in value]
    return value


@router.get("/api/lesson/{lesson_id}")
async def get_lesson(lesson_id: str, response: Response) -> dict:
    """Return one shared lesson using the same public shape as generation."""
    if not _LESSON_ID.fullmatch(lesson_id):
        raise HTTPException(status_code=404, detail="Lesson not found")

    doc = await peek_lesson(lesson_id)
    if not doc or doc.get("name_bucket") != "*":
        raise HTTPException(status_code=404, detail="Lesson not found")
    lesson = doc.get("lesson")
    if not isinstance(lesson, dict):
        logger.warning("Cached lesson payload is invalid for %s", lesson_id[:12])
        raise HTTPException(status_code=404, detail="Lesson not found")

    # Public links have no learner name to substitute into shared narration.
    payload = personalize({key: lesson[key] for key in _LESSON_FIELDS if key in lesson}, "")
    payload["lesson_id"] = lesson_id
    payload["from_cache"] = True
    payload["meta"] = {key: doc[key] for key in _META_FIELDS if key in doc}
    response.headers["Cache-Control"] = "public, max-age=300"
    return _without_ids(payload)
