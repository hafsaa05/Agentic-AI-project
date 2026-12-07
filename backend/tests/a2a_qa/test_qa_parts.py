from __future__ import annotations

import asyncio
import json

import pytest
from a2a.types import Message, Part, Role

from backend.a2a_agents import protocol


def run(coro):
    return asyncio.run(coro)


def text_part(text: str, media_type: str | None = None) -> Part:
    kwargs = {"text": text}
    if media_type is not None:
        kwargs["media_type"] = media_type
    return Part(**kwargs)


def data_part(value: dict) -> Part:
    return Part(data={"struct_value": value})


def test_json_part_is_unicode_json_and_round_trips_urdu():
    part = protocol.json_part({"topic": "کششِ ثقل", "name": "علی"})
    assert part.media_type == "application/json"
    assert json.loads(part.text) == {"topic": "کششِ ثقل", "name": "علی"}


def test_read_payload_prefers_the_first_json_object():
    parts = [text_part("ordinary"), text_part('{"skill":"research","n":3}', "application/json"),
             text_part('{"later":true}', "application/json")]
    assert protocol.read_payload(parts) == {"skill": "research", "n": 3}


def test_read_payload_accepts_object_json_without_media_type():
    assert protocol.read_payload([text_part('{"topic":"x"}')]) == {"topic": "x"}


def test_read_payload_joins_plain_text_and_ignores_blank_lines():
    assert protocol.read_payload([text_part("  hello "), text_part(""), text_part("world")]) == {"text": "hello\nworld"}


@pytest.mark.parametrize("raw", ["[]", "1", "true", "null", '"text"'])
def test_non_object_json_becomes_plain_text(raw):
    assert protocol.read_payload([text_part(raw, "application/json")]) == {"text": raw}


def test_invalid_json_is_not_silently_returned_as_an_empty_payload():
    assert protocol.read_payload([text_part("{broken", "application/json")]) == {"text": "{broken"}


def test_mixed_parts_can_use_data_object_before_text():
    assert protocol.read_payload([data_part({"step": 4, "scene": 2}), text_part("ignored")]) == {"step": 4.0, "scene": 2.0}


def test_read_json_only_accepts_explicit_json_text_parts():
    assert protocol.read_json([text_part('{"n":7}')]) is None
    assert protocol.read_json([text_part("bad", "application/json"), text_part('{"n":7}', "application/json")]) == {"n": 7}


def test_read_json_skips_non_object_json():
    assert protocol.read_json([text_part("[1]", "application/json"), text_part("null", "application/json")]) is None


def test_message_text_excludes_json_parts_and_preserves_order():
    message = Message(message_id="m", role=Role.ROLE_USER, parts=[
        text_part("first", "text/plain"), protocol.json_part({"hidden": True}), text_part("second", "text/plain")
    ])
    assert protocol.message_text(message) == "first\nsecond"


def test_message_text_handles_none_and_empty_message():
    assert protocol.message_text(None) == ""
    assert protocol.message_text(Message(message_id="m", role=Role.ROLE_USER)) == ""


def test_json_parts_preserve_large_integer_exactly():
    value = 2**63 + 17
    payload = protocol.read_payload([protocol.json_part({"step": value, "scene": 3})])
    assert payload["step"] == value and isinstance(payload["step"], int)


def test_json_parts_preserve_nested_lesson_indexes_as_ints():
    lesson = {"steps": [{"scene": 0, "index": 2147483648}], "quizzes": [{"scene": 2}]}
    round_trip = protocol.read_payload([protocol.json_part(lesson)])
    assert round_trip == lesson
    assert all(isinstance(x, int) for x in [round_trip["steps"][0]["scene"], round_trip["steps"][0]["index"], round_trip["quizzes"][0]["scene"]])


def test_huge_payload_is_not_truncated_by_reader():
    value = "x" * 200_000
    assert protocol.read_payload([protocol.json_part({"text": value})])["text"] == value


def test_media_type_with_parameters_is_not_treated_as_json():
    part = text_part('{"topic":"x"}', "application/json; charset=utf-8")
    assert protocol.read_payload([part]) == {"topic": "x"}


def test_json_part_serializes_false_zero_and_empty_values():
    value = {"ok": False, "count": 0, "items": [], "value": None}
    assert protocol.read_payload([protocol.json_part(value)]) == value


def test_read_payload_returns_empty_object_for_no_parts():
    assert protocol.read_payload([]) == {}
    assert protocol.read_payload(None) == {}
