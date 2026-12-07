"""Exercise lesson tools without model calls, network access or database access."""

from __future__ import annotations

import asyncio
import copy
import importlib
import os
import subprocess
import sys
from typing import Any

import pytest
from mcp.client import Client
from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError


@pytest.fixture
def lessons() -> Any:
    return importlib.import_module("backend.mcp_lessons")


@pytest.fixture
def lesson() -> dict:
    return {
        "title": "How arrays work", "lesson_id": "array-cache-123", "from_cache": False,
        "scene_count": 2, "dsl_version": 2, "include_quiz": True,
        "steps": [
            {"scene": scene, "scene_title": title, "narration": narration,
             "draws": [], "blocks": [{"block": "heading", "text": title}]}
            for scene, title, narration in [
                (0, "Arrays", "An array stores values."),
                (0, "Arrays", "  Values   have indexes.  "),
                (0, "Arrays", "The first index is zero."),
                (1, "Access", "Use an index to find a value."),
                (1, "Access", "Lookups take constant time."),
            ]
        ],
        "quizzes": [{"scene": 1, "scene_title": "Access", "questions": [
            {"question": question, "options": [
                {"label": label, "text": text}
                for label, text in zip("ABCD", ["Zero", "One", "Two", "Three"])
            ], "correct": correct, "explanation": explanation, "difficulty": difficulty}
            for question, correct, explanation, difficulty in [
                ("What is the first index?", "A", "Indexes start at zero.", "easy"),
                ("Which index follows zero?", "B", "One follows zero.", "easy"),
                ("What is the third index?", "C", "The third index is two.", "medium"),
            ]
        ]}],
    }


def _pretend_stored(monkeypatch: pytest.MonkeyPatch, stored: bool = True) -> None:
    """The link check reads the lesson cache; never touch MongoDB in tests."""
    from backend import lesson_cache

    async def peek(key: str) -> dict | None:
        return {"_id": key} if stored else None

    async def peek_many(keys: list[str]) -> dict[str, dict]:
        return {}

    monkeypatch.setattr(lesson_cache, "peek_lesson", peek)
    monkeypatch.setattr(lesson_cache, "peek_lessons", peek_many)


@pytest.fixture
def fake_generator(monkeypatch: pytest.MonkeyPatch, lesson: dict) -> list[dict]:
    from backend import lesson_generator

    calls: list[dict] = []

    async def generate(**kwargs: Any) -> dict:
        calls.append(kwargs)
        return copy.deepcopy(lesson)

    monkeypatch.setattr(lesson_generator, "generate_lesson", generate)
    _pretend_stored(monkeypatch)
    monkeypatch.delenv("MCP_ALLOW_WEB_SEARCH", raising=False)
    monkeypatch.delenv("PUBLIC_APP_URL", raising=False)
    return calls


@pytest.fixture
def server(lessons: Any, monkeypatch: pytest.MonkeyPatch) -> MCPServer:
    # These tests cover the opt-in server engine (Sir Jee's own LLM keys); the
    # default client engine is covered in test_mcp_authoring.py.
    monkeypatch.setenv("MCP_LESSON_ENGINE", "server")
    server = MCPServer("t")
    lessons.register(server)
    return server


def test_import_stays_light() -> None:
    result = subprocess.run(
        [sys.executable, "-B", "-c", "import sys, backend.mcp_lessons; "
         "print(any(m in sys.modules for m in "
         "['backend.lesson_generator','backend.main','google.adk','google.genai']))"],
        capture_output=True, text=True, check=False,
        env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"},
    )
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == "False"


@pytest.mark.asyncio
async def test_defaults_and_full_detail(server: MCPServer, fake_generator: list[dict]) -> None:
    async with Client(server) as client:
        result = await client.call_tool("generate_lesson", {"topic": "  arrays   and indexes "})
        full = await client.call_tool("generate_lesson", {"topic": "arrays", "detail": "full"})
    assert not result.is_error
    assert all(text in result.content[0].text for text in ["How arrays work", "Scene 1", "array-cache-123"])
    assert result.structured_content["scenes"][0] == {
        "index": 0, "title": "Arrays", "points": [
            "An array stores values.", "Values have indexes.", "The first index is zero.",
        ],
    }
    assert result.structured_content["quiz_count"] == 3
    assert "steps" not in result.structured_content
    assert len(full.structured_content["steps"]) == 5
    assert len(full.structured_content["quizzes"]) == 1
    assert {key: fake_generator[0][key] for key in [
        "topic", "length", "web_search", "include_quiz", "name", "age_group", "difficulty", "trace",
    ]} == {"topic": "arrays and indexes", "length": "short", "web_search": False,
           "include_quiz": False, "name": "Ayaan", "age_group": "18-25",
           "difficulty": "beginner", "trace": None}


@pytest.mark.asyncio
async def test_age_and_level_normalized(server: MCPServer, fake_generator: list[dict]) -> None:
    async with Client(server) as client:
        result = await client.call_tool("generate_lesson", {"topic": "arrays", "age": "7", "level": "Advanced"})
    assert not result.is_error
    assert fake_generator[0]["age_group"] == "6-10"
    assert fake_generator[0]["difficulty"] == "advanced"


@pytest.mark.parametrize(("args", "message"), [
    ({"topic": "x"}, "topic must be 2-200 characters"),
    ({"topic": "x" * 201}, "topic must be 2-200 characters"),
    ({"topic": "<script>alert(1)</script>"}, "HTML"),
    ({"age": "0"}, "age must be"),
    ({"level": "expert"}, "level must be"),
    ({"web_search": True}, "web search is switched off"),
])
@pytest.mark.asyncio
async def test_invalid_input_never_generates(server: MCPServer, fake_generator: list[dict],
                                            args: dict, message: str) -> None:
    async with Client(server) as client:
        result = await client.call_tool("generate_lesson", {"topic": "arrays", **args})
    assert result.is_error
    assert message in result.content[0].text
    assert fake_generator == []


@pytest.mark.asyncio
async def test_web_search_opt_in(server: MCPServer, fake_generator: list[dict], monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("MCP_ALLOW_WEB_SEARCH", "true")
    async with Client(server) as client:
        result = await client.call_tool("generate_lesson", {"topic": "arrays", "web_search": True})
    assert not result.is_error
    assert fake_generator[0]["web_search"] is True


@pytest.mark.parametrize(("error", "message"), [
    (ValueError("invalid"), "could not make a valid lesson"),
    (RuntimeError("sk-ant-SECRET"), "failed inside Sir Jee"),
    (TimeoutError(), "took longer than"),
])
@pytest.mark.asyncio
async def test_generation_errors_are_safe(server: MCPServer, fake_generator: list[dict],
                                         monkeypatch: pytest.MonkeyPatch, error: Exception, message: str) -> None:
    from backend import lesson_generator

    async def generate(**kwargs: Any) -> dict:
        raise error

    monkeypatch.setattr(lesson_generator, "generate_lesson", generate)
    async with Client(server) as client:
        result = await client.call_tool("generate_lesson", {"topic": "arrays"})
    assert result.is_error
    assert message in result.content[0].text
    assert "SECRET" not in result.content[0].text


@pytest.mark.asyncio
async def test_deadline_releases_slot(server: MCPServer, lessons: Any, fake_generator: list[dict],
                                     lesson: dict, monkeypatch: pytest.MonkeyPatch) -> None:
    from backend import lesson_generator

    async def slow(**kwargs: Any) -> dict:
        await asyncio.sleep(2)
        return lesson

    async def fast(**kwargs: Any) -> dict:
        return lesson

    monkeypatch.setattr(lessons, "LESSON_TIMEOUT_SECONDS", 0.2)
    monkeypatch.setattr(lesson_generator, "generate_lesson", slow)
    async with Client(server) as client:
        result = await client.call_tool("generate_lesson", {"topic": "arrays"})
        monkeypatch.setattr(lesson_generator, "generate_lesson", fast)
        retry = await client.call_tool("generate_lesson", {"topic": "arrays"})
    assert result.is_error
    assert "took longer than 0.2 s" in result.content[0].text
    assert not retry.is_error


@pytest.mark.asyncio
async def test_concurrent_lessons_wait_then_report_busy(server: MCPServer, lessons: Any,
                                                       fake_generator: list[dict], lesson: dict,
                                                       monkeypatch: pytest.MonkeyPatch) -> None:
    from backend import lesson_generator

    active = 0
    maximum = 0

    async def generate(**kwargs: Any) -> dict:
        nonlocal active, maximum
        active += 1
        maximum = max(maximum, active)
        try:
            await asyncio.sleep(1)
            return lesson
        finally:
            active -= 1

    monkeypatch.setattr(lessons, "LESSON_SLOT_WAIT_SECONDS", 0.1)
    monkeypatch.setattr(lesson_generator, "generate_lesson", generate)
    async with Client(server) as client:
        results = await asyncio.gather(*[
            client.call_tool("generate_lesson", {"topic": "arrays"}) for _ in range(2)
        ])
    assert maximum == 1
    assert sum(not result.is_error for result in results) == 1
    assert any("already making a lesson" in result.content[0].text for result in results)


@pytest.mark.parametrize("base", [None, "https://sirjee.example/"])
@pytest.mark.asyncio
async def test_board_link(server: MCPServer, fake_generator: list[dict],
                          monkeypatch: pytest.MonkeyPatch, base: str | None) -> None:
    if base:
        monkeypatch.setenv("PUBLIC_APP_URL", base)
    else:
        monkeypatch.delenv("PUBLIC_APP_URL", raising=False)
    async with Client(server) as client:
        result = await client.call_tool("generate_lesson", {"topic": "arrays"})
    expected = "https://sirjee.example/lesson/array-cache-123" if base else None
    assert result.structured_content["link"] == expected
    # Without a base URL the reply still says where the lesson is.
    assert result.structured_content["link_path"] == "/lesson/array-cache-123"
    assert (expected or "/lesson/array-cache-123 on the Sir Jee website") in result.content[0].text


@pytest.mark.parametrize("headers,expected", [
    ({"host": "sirjee.example"}, "http://sirjee.example"),
    ({"host": "internal:8080", "x-forwarded-host": "sirjee.app", "x-forwarded-proto": "https"}, "https://sirjee.app"),
    ({"host": "evil.example/path"}, ""),
    ({}, ""),
])
def test_an_http_call_links_to_the_site_it_came_in_on(headers: dict, expected: str) -> None:
    from types import SimpleNamespace

    from backend.mcp_access import _site_base

    request = SimpleNamespace(url=SimpleNamespace(scheme="http"))
    ctx = SimpleNamespace(request_context=SimpleNamespace(request=request))
    assert _site_base(ctx, headers) == expected


@pytest.mark.asyncio
async def test_progress_with_and_without_callback(server: MCPServer, fake_generator: list[dict],
                                                  lesson: dict, monkeypatch: pytest.MonkeyPatch) -> None:
    from backend import lesson_generator

    updates: list[tuple] = []

    async def callback(progress: float, total: float | None, message: str | None) -> None:
        updates.append((progress, total, message))

    async def generate(**kwargs: Any) -> dict:
        for _ in range(2):
            kwargs["progress"]({"type": "stage", "stage": "research", "status": "start"})
        return lesson

    monkeypatch.setattr(lesson_generator, "generate_lesson", generate)
    async with Client(server) as client:
        result = await client.call_tool("generate_lesson", {"topic": "arrays"}, progress_callback=callback)
        plain = await client.call_tool("generate_lesson", {"topic": "arrays"})
    assert not result.is_error and not plain.is_error
    assert updates and all(update[2] == "research start" for update in updates)
    assert [update[0] for update in updates] == sorted({update[0] for update in updates})


@pytest.mark.asyncio
async def test_make_quiz(server: MCPServer, fake_generator: list[dict]) -> None:
    async with Client(server) as client:
        result = await client.call_tool("make_quiz", {"topic": "arrays"})
    assert not result.is_error
    assert "Q1." in result.content[0].text and "Answer:" in result.content[0].text
    questions = result.structured_content["questions"]
    assert len(questions) == 3
    assert questions[0] == {"question": "What is the first index?", "options": {
        "A": "Zero", "B": "One", "C": "Two", "D": "Three",
    }, "answer": "A", "explanation": "Indexes start at zero."}
    assert fake_generator[0]["include_quiz"] is True
    assert fake_generator[0]["length"] == "short"
    assert fake_generator[0]["web_search"] is False


@pytest.mark.asyncio
async def test_make_quiz_reuses_a_stored_lesson_of_any_length(
    server: MCPServer, fake_generator: list[dict], lesson: dict, monkeypatch: pytest.MonkeyPatch,
) -> None:
    from backend import mcp_authoring

    asked: list[str] = []

    async def find_cached_many(reqs: list[dict], include_quiz: bool) -> list[dict | None]:
        asked.extend(req["length"] for req in reqs)
        return [{**copy.deepcopy(lesson), "from_cache": True} if req["length"] == "detailed" else None
                for req in reqs]

    monkeypatch.setattr(mcp_authoring, "find_cached_many", find_cached_many)
    async with Client(server) as client:
        result = await client.call_tool("make_quiz", {"topic": "arrays", "count": 3})
    assert not result.is_error
    assert fake_generator == []  # nothing generated, nothing paid for
    assert asked == ["short", "detailed", "max", "micro"]  # one query for every length
    assert result.structured_content["from_cache"] is True
    assert len(result.structured_content["questions"]) == 3


@pytest.mark.asyncio
async def test_make_quiz_skips_a_stored_lesson_without_a_quiz(
    server: MCPServer, fake_generator: list[dict], lesson: dict, monkeypatch: pytest.MonkeyPatch,
) -> None:
    from backend import mcp_authoring

    async def find_cached_many(reqs: list[dict], include_quiz: bool) -> list[dict | None]:
        return [{**lesson, "quizzes": []} if req["length"] == "short" else None for req in reqs]

    monkeypatch.setattr(mcp_authoring, "find_cached_many", find_cached_many)
    async with Client(server) as client:
        result = await client.call_tool("make_quiz", {"topic": "arrays"})
    assert not result.is_error
    assert len(fake_generator) == 1
    assert result.structured_content["from_cache"] is False


@pytest.mark.asyncio
async def test_make_quiz_empty(server: MCPServer, fake_generator: list[dict],
                               lesson: dict, monkeypatch: pytest.MonkeyPatch) -> None:
    from backend import lesson_generator

    async def generate(**kwargs: Any) -> dict:
        return {**lesson, "quizzes": []}

    monkeypatch.setattr(lesson_generator, "generate_lesson", generate)
    async with Client(server) as client:
        result = await client.call_tool("make_quiz", {"topic": "arrays"})
    assert result.is_error
    assert "no quiz this time" in result.content[0].text


def test_outline_robustness_and_bounds(lessons: Any, lesson: dict) -> None:
    assert lessons.lesson_outline({}, detail="outline")["scenes"] == []
    assert lessons.lesson_outline({"steps": None}, detail="full")["steps"] == []
    lesson["steps"] = [{"scene": 0, "narration": "a" * 301} for _ in range(8)]
    outline = lessons.lesson_outline(lesson, detail="outline")
    assert len(outline["scenes"][0]["points"]) == 6
    assert outline["scenes"][0]["points"][0] == "a" * 297 + "..."
    outline["from_cache"] = True
    assert "from Sir Jee's lesson cache" in lessons.render_outline(outline, "arrays")


def test_quiz_normalization_skips_malformed(lessons: Any, lesson: dict) -> None:
    questions = lesson["quizzes"][0]["questions"]
    questions[0]["options"] = {"A": "Zero", "B": "One", "C": "Two", "D": "Three"}
    questions[1]["options"] = ["Zero", "One", "Two", "Three"]
    questions[2]["correct"] = "invalid"
    questions.extend([None, {"question": "missing options"}])
    assert len(lessons.quiz_items(lesson)) == 2
    assert lessons.quiz_items({"quizzes": [None, {"questions": None}]}) == []


@pytest.mark.parametrize("malformed", [
    {"questions": 42},
    {"questions": [{"question": "Bad label", "correct": "A", "options": [
        {"label": [], "text": "Zero"}, {"label": "B", "text": "One"},
        {"label": "C", "text": "Two"}, {"label": "D", "text": "Three"},
    ]}]},
])
def test_malformed_checkpoint_cannot_break_quiz(lessons: Any, lesson: dict, malformed: dict) -> None:
    lesson["quizzes"].append(malformed)
    assert len(lessons.quiz_items(lesson)) == 3


@pytest.mark.asyncio
async def test_progress_failure_cannot_break_lesson(server: MCPServer, fake_generator: list[dict],
                                                   lesson: dict, monkeypatch: pytest.MonkeyPatch) -> None:
    from backend import lesson_generator
    from mcp.server.mcpserver import Context

    async def broken_report(self: Context, **kwargs: Any) -> None:
        raise RuntimeError("progress transport closed")

    async def generate(**kwargs: Any) -> dict:
        kwargs["progress"]({"type": "stage", "stage": "lesson", "status": "start"})
        return lesson

    monkeypatch.setattr(Context, "report_progress", broken_report)
    monkeypatch.setattr(lesson_generator, "generate_lesson", generate)
    async with Client(server) as client:
        result = await client.call_tool("generate_lesson", {"topic": "arrays"})
    assert not result.is_error
    assert result.structured_content["lesson_id"] == "array-cache-123"


@pytest.mark.parametrize(("length", "language", "message"), [
    ("long", "english", "micro, short, detailed, max"),
    ("short", "french", "english or urdu"),
])
@pytest.mark.asyncio
async def test_seam_validates_length_language(lessons: Any, fake_generator: list[dict],
                                              length: str, language: str, message: str) -> None:
    with pytest.raises(ToolError, match=message):
        await lessons.make_lesson("arrays", "18-25", "beginner", length, language, False, False, None)
    assert fake_generator == []


@pytest.mark.asyncio
async def test_tool_annotations(server: MCPServer) -> None:
    async with Client(server) as client:
        tools = (await client.list_tools()).tools
    assert {tool.name for tool in tools} == {"generate_lesson", "make_quiz", "submit_lesson", "submit_quiz",
                                             "draw_figure", "check_figure"}
    for tool in tools:
        assert "ctx" not in tool.input_schema["properties"]
        assert len(tool.description) <= 900
        assert tool.annotations.destructive_hint is False
        assert tool.annotations.idempotent_hint is True
    for name in ("submit_quiz", "draw_figure", "check_figure"):
        assert next(t for t in tools if t.name == name).annotations.read_only_hint is True
    for tool in tools:
        if tool.name.startswith("submit_") or tool.name.endswith("_figure"):
            assert tool.annotations.open_world_hint is False
            continue
        assert tool.annotations.read_only_hint is False
        assert tool.annotations.destructive_hint is False
        assert tool.annotations.idempotent_hint is True
        assert tool.annotations.open_world_hint is True
        assert "ctx" not in tool.input_schema["properties"]
        assert len(tool.description) <= 900


def test_link_quotes_cache_key(lessons: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PUBLIC_APP_URL", " https://sirjee.example/// ")
    assert lessons.lesson_link("a/b ?") == "https://sirjee.example/lesson/a%2Fb%20%3F"
    assert lessons.lesson_link(None) is None


def test_mcp_learner_name_lands_in_the_shared_cache_pool(lessons: Any) -> None:
    # A generic name ("Learner") goes to a private pool: no sharing with web
    # users and the /lesson/<id> link (shared pool only) would always 404.
    from backend.lesson_cache import GENERIC_NAMES, name_bucket

    assert lessons.MCP_LEARNER_NAME.lower() not in GENERIC_NAMES
    assert name_bucket(lessons.MCP_LEARNER_NAME, "bubble sort") == "*"


@pytest.mark.asyncio
async def test_learner_name_is_stripped_and_link_only_for_shared_lessons(
    monkeypatch: pytest.MonkeyPatch, server: MCPServer, lessons: Any, lesson: dict,
) -> None:
    from backend import lesson_generator

    named = copy.deepcopy(lesson)
    named["steps"][0]["narration"] = f"{lessons.MCP_LEARNER_NAME}, an array stores values."

    async def generate(**kwargs: Any) -> dict:
        return copy.deepcopy(named)

    monkeypatch.setattr(lesson_generator, "generate_lesson", generate)
    _pretend_stored(monkeypatch)
    monkeypatch.setenv("PUBLIC_APP_URL", "https://sirjee.example")
    async with Client(server) as client:
        shared = await client.call_tool("generate_lesson", {"topic": "arrays", "detail": "full"})
        assert not shared.is_error
        assert lessons.MCP_LEARNER_NAME not in shared.content[0].text
        assert "An array stores values." in shared.content[0].text
        assert shared.structured_content["steps"][0]["narration"] == "An array stores values."
        assert shared.structured_content["link"] == "https://sirjee.example/lesson/array-cache-123"
        # A topic containing the name forces a private pool: no link offered.
        private = await client.call_tool("generate_lesson", {"topic": f"the story of {lessons.MCP_LEARNER_NAME}"})
        assert not private.is_error
        assert private.structured_content["link"] is None


@pytest.mark.asyncio
async def test_no_link_when_the_lesson_was_not_stored(
    monkeypatch: pytest.MonkeyPatch, server: MCPServer, fake_generator: list[dict],
) -> None:
    # Cache off, quiz failed or database down: the lesson was never stored, so
    # /lesson/<id> would 404. Offer no link rather than a broken one.
    _pretend_stored(monkeypatch, stored=False)
    monkeypatch.setenv("PUBLIC_APP_URL", "https://sirjee.example")
    async with Client(server) as client:
        result = await client.call_tool("generate_lesson", {"topic": "arrays"})
    assert not result.is_error
    assert result.structured_content["link"] is None
