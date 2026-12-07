"""LLM_PRIMARY=groq helpers: JSON-object gate and table-shaped compare diagrams."""

from backend.lesson_generator import _is_json_object
from backend.models.lesson import _norm_compare


def test_json_object_gate_accepts_objects_and_fences():
    assert _is_json_object('{"title": "x"}')
    assert _is_json_object('```json\n{"title": "x"}\n```')


def test_json_object_gate_rejects_non_objects():
    assert not _is_json_object("")
    assert not _is_json_object("[1, 2]")
    assert not _is_json_object('{"title": "trunc')
    assert not _is_json_object("Sure! Here is your lesson")


def test_table_shaped_compare_is_transposed_into_columns():
    kind, fields = _norm_compare(
        {
            "kind": "compare",
            "columns": ["Ionic", "Covalent"],
            "rows": [["electrons transferred", "electrons shared"], ["metal + nonmetal", "nonmetals"]],
        },
        0, 0,
    )
    assert kind == "compare"
    assert fields["columns"] == [
        {"header": "Ionic", "rows": ["electrons transferred", "metal + nonmetal"]},
        {"header": "Covalent", "rows": ["electrons shared", "nonmetals"]},
    ]


def test_table_rows_with_leading_label_cell_drop_the_label():
    _kind, fields = _norm_compare(
        {"columns": ["Ionic", "Covalent"], "rows": [["Bond", "transfer", "share"]]}, 0, 0,
    )
    assert [c["rows"] for c in fields["columns"]] == [["transfer"], ["share"]]


def test_column_shaped_compare_is_unchanged():
    _kind, fields = _norm_compare(
        {"columns": [{"header": "A", "rows": ["x"]}, {"header": "B", "rows": ["y"]}]}, 0, 0,
    )
    assert fields["columns"] == [{"header": "A", "rows": ["x"]}, {"header": "B", "rows": ["y"]}]


def test_long_rate_limit_hands_off_instead_of_waiting(monkeypatch):
    import asyncio
    import io
    import urllib.error

    import pytest

    import backend.fallback_llm as fb

    calls = []

    def _limited(label, base_url, api_key, model, messages, tokens, timeout, json_mode=False):
        calls.append(label)
        raise urllib.error.HTTPError(
            "u", 429, "rate", {}, io.BytesIO(b'{"error":{"message":"Please try again in 20.5s"}}'),
        )

    async def _no_sleep(_s):
        raise AssertionError("must not wait out a long rate-limit window")

    monkeypatch.setattr(fb, "_chat_sync", _limited)
    monkeypatch.setattr(fb, "_PROVIDERS", [("GROQ", "u", "k", "m", 0)])
    monkeypatch.setattr(fb.asyncio, "sleep", _no_sleep)
    with pytest.raises(urllib.error.HTTPError):
        asyncio.run(fb._chat([{"role": "user", "content": "hi"}], rungs="openai", max_rate_wait=6.0))
    assert calls == ["GROQ"]


def test_lesson_problem_flags_structurally_broken_lessons():
    from backend.lesson_generator import _lesson_problem

    broken = '{"title": "x", "scenes": [{"title": "a", "steps": ["oops"]}]}'
    assert "must be an object" in _lesson_problem(broken, True, "detailed")
    assert _lesson_problem("[1]", True, "detailed") == "not a JSON object"
    assert _lesson_problem("not json", True, "detailed")
