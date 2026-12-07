"""The default MCP lesson engine: the calling model writes, Sir Jee spends no AI credits.

Every test here runs with all of Sir Jee's LLM / TTS entry points replaced by
functions that fail the test, and with outbound sockets blocked, so a regression
that quietly reaches Groq, Gemini, Claude or the TTS model cannot pass.
"""

from __future__ import annotations

import copy
import json
import socket
from typing import Any

import pytest
from mcp.client import Client
from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError

from backend import lesson_cache, mcp_authoring, mcp_lessons
from backend.mcp_access import Caller

LESSON = {
    "title": "Bubble Sort",
    "scenes": [
        {
            "scene_title": "Neighbours swap",
            "steps": [
                {"narration": "Bubble sort compares neighbours and swaps them when they are out of order.",
                 "blocks": [{"block": "heading", "text": "Bubble Sort"},
                            {"block": "diagram", "kind": "flow", "caption": "One pass",
                             "items": ["Compare a pair", "Swap if needed", "Move right"]}]},
                {"narration": "After one pass, the largest value has bubbled to the end.",
                 "blocks": [{"block": "bullet", "text": "Largest value reaches the end"}]},
            ],
        },
        {
            "scene_title": "Passes",
            "steps": [
                {"narration": "We repeat passes until a pass makes no swaps.",
                 "blocks": [{"block": "heading", "text": "Repeat passes"},
                            {"block": "bullet", "text": "Stop when nothing swaps"}]},
            ],
        },
    ],
}


def _questions(n: int = 3) -> list[dict]:
    return [
        {"question": f"Question {i}?", "options": [{"label": x, "text": f"option {x}{i}"} for x in "ABCD"],
         "correct": "B", "difficulty": "easy", "explanation": "Because."}
        for i in range(n)
    ]


def _with_quiz(scenes: list[int]) -> dict:
    lesson = copy.deepcopy(LESSON)
    lesson["quizzes"] = [{"scene": s, "scene_title": "Check", "questions": _questions()} for s in scenes]
    return lesson


@pytest.fixture(autouse=True)
def no_ai_credits(monkeypatch: pytest.MonkeyPatch) -> dict:
    """Fail on any LLM / TTS call or outbound connection; keep the cache in memory."""
    from backend import fallback_llm, lesson_generator, live_glyph, narration_api, tts

    def forbid(name: str):
        def fail(*_args: Any, **_kwargs: Any):
            pytest.fail(f"client engine reached {name}: that spends the app's AI credits")
        return fail

    for module, names in [
        (lesson_generator, ["generate_lesson", "generate_quizzes", "_drive_gemini", "generate_lesson_fallback",
                            "generate_research_fallback", "generate_quizzes_fallback", "attach_live_glyphs"]),
        (fallback_llm, ["generate_lesson_fallback", "generate_research_fallback", "generate_quizzes_fallback"]),
        (live_glyph, ["attach_live_glyphs", "_attach_auto", "_attach_runs", "draw_live", "_choose", "_ask",
                      "_ask_gemini", "_ask_groq", "_review", "_review_trace", "_judge", "_keep"]),
        (tts, ["synthesize"]),
        (narration_api, ["synthesize"]),
        (mcp_lessons, ["make_lesson"]),
    ]:
        for name in names:
            if hasattr(module, name):
                monkeypatch.setattr(module, name, forbid(f"{module.__name__}.{name}"))
    real_connect = socket.socket.connect

    def local_only(sock: socket.socket, address: Any) -> Any:
        # The event loop's own self-pipe connects over loopback on Windows.
        host = address[0] if isinstance(address, tuple) else str(address)
        if host not in ("127.0.0.1", "::1", "localhost"):
            pytest.fail(f"client engine opened a connection to {host}: that can spend the app's AI credits")
        return real_connect(sock, address)

    monkeypatch.setattr(socket.socket, "connect", local_only)

    store: dict[str, dict] = {}

    async def peek(key: str) -> dict | None:
        return copy.deepcopy(store.get(key))

    async def put(key: str, lesson: dict, meta: dict) -> None:
        store[key] = {"_id": key, "lesson": copy.deepcopy(lesson), **meta}

    async def peek_many(keys: list[str]) -> dict[str, dict]:
        return {key: copy.deepcopy(store[key]) for key in keys if key in store}

    monkeypatch.setattr(lesson_cache, "peek_lesson", peek)
    monkeypatch.setattr(lesson_cache, "peek_lessons", peek_many)
    monkeypatch.setattr(lesson_cache, "put_lesson", put)
    monkeypatch.delenv("MCP_LESSON_ENGINE", raising=False)
    monkeypatch.setenv("PUBLIC_APP_URL", "https://sirjee.example")
    return store


@pytest.fixture
def server() -> MCPServer:
    server = MCPServer("t")
    mcp_lessons.register(server)
    return server


def test_engine_defaults_to_client(monkeypatch: pytest.MonkeyPatch) -> None:
    assert mcp_authoring.lesson_engine() == "client"
    monkeypatch.setenv("MCP_LESSON_ENGINE", "SERVER")
    assert mcp_authoring.lesson_engine() == "server"
    monkeypatch.setenv("MCP_LESSON_ENGINE", "typo")
    assert mcp_authoring.lesson_engine() == "client"


@pytest.mark.asyncio
async def test_full_lesson_flow_spends_no_ai_credits(server: MCPServer, no_ai_credits: dict) -> None:
    args = {"topic": "Bubble sort", "age": "15", "level": "intermediate", "length": "short", "include_quiz": True}
    async with Client(server) as client:
        brief = (await client.call_tool("generate_lesson", args)).structured_content
        assert brief["status"] == "write_lesson"
        assert brief["submit_args"]["age"] == "14-17" or brief["submit_args"]["age"]
        submit = {**{k: brief["submit_args"][k] for k in ("topic", "age", "level", "length", "language",
                                                        "include_quiz")}, "lesson": _with_quiz([1])}
        result = await client.call_tool("submit_lesson", submit)
        assert not result.is_error, result.content[0].text
        done = result.structured_content
        assert done["status"] == "ready" and done["stored"] is True and done["engine"] == "client"
        # 2 written scenes + Sir Jee's computed bubble sort dry run, told as its own scene (no model call).
        assert done["scene_count"] == 3 and done["quiz_count"] == 3
        assert done["link"] == f"https://sirjee.example/lesson/{done['lesson_id']}"
        assert "Open on the board: https://sirjee.example/lesson/" in result.content[0].text

        again = (await client.call_tool("generate_lesson", args)).structured_content
        assert again["status"] == "ready" and again["lesson_id"] == done["lesson_id"]
        assert again["from_cache"] is True

    doc = no_ai_credits[done["lesson_id"]]
    assert doc["author"] == "mcp-client" and doc["name_bucket"] == "*"
    assert doc["prompt_fingerprint"].startswith("mcp-client:")
    assert doc["lesson"]["include_quiz"] is True
    # The checkpoint written for "Passes" still follows "Passes" after the run scene went in.
    passes = next(s["scene"] for s in doc["lesson"]["steps"] if s.get("scene_title") == "Passes")
    assert doc["lesson"]["quizzes"][0]["scene"] == passes


@pytest.mark.asyncio
async def test_client_lessons_never_reach_web_learners(no_ai_credits: dict) -> None:
    """A web learner's cache key (Sir Jee's own fingerprint) never equals a client lesson's key."""
    req = mcp_authoring.normalize_request("bubble sort", "18-25", "beginner", "short", "english")
    client_key = mcp_authoring.client_key(req, False)
    assert client_key not in mcp_authoring._server_keys(req, False)


@pytest.mark.asyncio
async def test_sir_jees_own_cached_lesson_is_preferred(no_ai_credits: dict) -> None:
    req = mcp_authoring.normalize_request("bubble sort", "18-25", "beginner", "short", "english")
    server_key = mcp_authoring._server_keys(req, False)[0]
    no_ai_credits[server_key] = {"lesson": {"title": "Theirs", "steps": [{"narration": "Hi {{name}}."}]},
                                 "name_bucket": "*"}
    no_ai_credits[mcp_authoring.client_key(req, False)] = {"lesson": {"title": "Mine", "steps": []},
                                                           "name_bucket": "*"}
    found = await mcp_authoring.find_cached(req, False)
    assert found["title"] == "Theirs" and found["lesson_id"] == server_key
    assert found["steps"][0]["narration"] == "Hi."


def test_brief_carries_sir_jees_rules() -> None:
    from backend import lesson_generator as gen
    from backend.learner_levels import AGE_GROUP_GUIDELINES

    req = mcp_authoring.normalize_request("photosynthesis", "8", "beginner", "micro", "urdu")
    brief = mcp_authoring.lesson_brief(req, False, False)
    text = brief["instructions"]
    assert gen.ACTIVE_DSL_PROMPT in text
    assert gen.LENGTH_INSTRUCTIONS["micro"] in text and gen.TEACH_ONLY_DIRECTIVE in text
    assert AGE_GROUP_GUIDELINES["6-10"] in text
    assert "Urdu" in text and "QUIZ (include_quiz=true)" not in text
    assert "trace_algorithm" in text and "not address the learner by name" in text
    assert brief["submit_args"]["include_quiz"] is False

    quiz_brief = mcp_authoring.lesson_brief(
        mcp_authoring.normalize_request("photosynthesis", "30", "advanced", "detailed", "english"), True, True,
    )
    assert "QUIZ (include_quiz=true)" in quiz_brief["instructions"]
    assert "medium, medium, hard" in quiz_brief["instructions"]
    assert gen.TEACH_ONLY_DIRECTIVE not in quiz_brief["instructions"]
    assert "own web search" in quiz_brief["instructions"]
    assert "write_lesson" in json.dumps(quiz_brief)


@pytest.mark.asyncio
@pytest.mark.parametrize("args,message", [
    ({"topic": "x"}, "2-200 characters"),
    ({"topic": "bubble sort", "age": "200"}, "age"),
    ({"topic": "bubble sort", "level": "wizard"}, "level"),
])
async def test_bad_requests_get_clear_errors(server: MCPServer, args: dict, message: str) -> None:
    async with Client(server) as client:
        result = await client.call_tool("generate_lesson", args)
    assert result.is_error and message in result.content[0].text.lower()


@pytest.mark.asyncio
@pytest.mark.parametrize("lesson,include_quiz,message", [
    ({"title": "x"}, False, "must have 'scenes'"),
    ({"scenes": []}, False, "title"),
    (LESSON, True, "no \"quizzes\" array"),
    (_with_quiz([0]), True, "checkpoints go at scenes [1]"),
    ({"title": "T", "scenes": [{"scene_title": "S", "steps": [{"narration": "n", "blocks": []}]}]}, False,
     "no scenes with drawable content"),
])
async def test_rejected_lessons_say_what_to_fix(server: MCPServer, lesson: dict, include_quiz: bool,
                                               message: str, no_ai_credits: dict) -> None:
    async with Client(server) as client:
        result = await client.call_tool("submit_lesson", {"topic": "bubble sort", "lesson": lesson,
                                                          "include_quiz": include_quiz})
    assert result.is_error
    assert message in result.content[0].text
    assert no_ai_credits == {}


def test_lesson_as_json_string_and_size_limit() -> None:
    req = mcp_authoring.normalize_request("bubble sort", "18-25", "beginner", "short", "english")
    result, _ = mcp_authoring.accept_lesson(req, False, "```json\n" + json.dumps(LESSON) + "\n```")
    assert result["scene_count"] == 3 and result["quizzes"] == []   # + the computed dry-run scene
    with pytest.raises(ToolError, match="not valid JSON"):
        mcp_authoring.accept_lesson(req, False, "{nope")
    huge = copy.deepcopy(LESSON)
    huge["scenes"][0]["steps"][0]["narration"] = "x" * 250_000
    with pytest.raises(ToolError, match="too large"):
        mcp_authoring.accept_lesson(req, False, huge)


@pytest.mark.asyncio
async def test_validator_repairs_are_reported(server: MCPServer) -> None:
    lesson = copy.deepcopy(LESSON)
    lesson["scenes"][1]["steps"][0]["blocks"].append({"block": "nonsense", "text": "?"})
    async with Client(server) as client:
        result = await client.call_tool("submit_lesson", {"topic": "bubble sort", "lesson": lesson})
    assert not result.is_error
    assert isinstance(result.structured_content["notes"], list)


@pytest.mark.asyncio
async def test_anonymous_http_caller_gets_no_stored_lesson(monkeypatch: pytest.MonkeyPatch,
                                                           server: MCPServer, no_ai_credits: dict) -> None:
    monkeypatch.setattr(mcp_lessons, "caller_from", lambda _ctx: Caller("http", "anonymous", False, "ip:1"))
    async with Client(server) as client:
        result = await client.call_tool("submit_lesson", {"topic": "bubble sort", "lesson": LESSON})
    done = result.structured_content
    assert not result.is_error
    assert done["stored"] is False and done["link"] is None and done["lesson_id"] is None
    assert "API token" in done["why_no_link"]
    assert no_ai_credits == {}


@pytest.mark.asyncio
async def test_unreachable_store_means_no_link(monkeypatch: pytest.MonkeyPatch, server: MCPServer) -> None:
    async def gone(_key: str) -> None:
        return None

    monkeypatch.setattr(lesson_cache, "peek_lesson", gone)
    async with Client(server) as client:
        done = (await client.call_tool("submit_lesson", {"topic": "bubble sort", "lesson": LESSON})).structured_content
    assert done["stored"] is False and done["link"] is None
    assert "unreachable" in done["why_no_link"]


@pytest.mark.asyncio
async def test_quiz_flow_spends_no_ai_credits(server: MCPServer) -> None:
    async with Client(server) as client:
        brief = await client.call_tool("make_quiz", {"topic": "fractions", "age": "12", "count": 4})
        assert brief.structured_content["status"] == "write_quiz"
        assert "Write 4 multiple-choice questions about: fractions" in brief.structured_content["instructions"]
        bad = await client.call_tool("make_quiz", {"topic": "fractions", "count": 50})
        assert bad.is_error and "count must be" in bad.content[0].text
        result = await client.call_tool("submit_quiz", {"topic": "fractions", "questions": [
            {"question": "1/2 + 1/4?", "options": {"A": "3/4", "B": "2/6", "C": "1/8", "D": "2/4"},
             "answer": "a", "explanation": "2/4 + 1/4 = 3/4."},
            {"question": "Half of 1?", "options": ["1/2", "1/3", "1/4", "1/5"], "answer": 0},
            {"question": "Broken", "options": {"A": "x"}, "answer": "A"},
        ]})
    assert not result.is_error
    done = result.structured_content
    assert [q["answer"] for q in done["questions"]] == ["A", "A"]
    assert done["questions"][1]["options"]["B"] == "1/3"
    assert done["problems"][1:] == ["Q3: needs 4 non-empty options labelled A, B, C, D"]
    assert done["problems"][0].startswith("Q2: kept, but has no 'explanation'")
    assert "Answer: A - 2/4 + 1/4 = 3/4." in result.content[0].text


@pytest.mark.parametrize("questions,message", [
    ([], "non-empty list"),
    ([{"question": "q?", "options": {"A": "1", "B": "1", "C": "2", "D": "3"}, "answer": "A"}], "same"),
    ([{"question": "q?", "options": {"A": "1", "B": "2", "C": "3", "D": "4"}, "answer": "E"}], "one of A"),
    ([{"options": {"A": "1", "B": "2", "C": "3", "D": "4"}, "answer": "A"}], "'question'"),
])
def test_quiz_problems(questions: list, message: str) -> None:
    if not questions:
        with pytest.raises(ToolError, match=message):
            mcp_authoring.accept_quiz(questions)
        return
    items, problems = mcp_authoring.accept_quiz(questions)
    assert items == [] and message in problems[0]


def test_quiz_accepts_wrapped_and_string_forms() -> None:
    q = {"question": "q?", "options": {"A": "1", "B": "2", "C": "3", "D": "4"}, "answer": "C"}
    assert mcp_authoring.accept_quiz({"questions": [q]})[0][0]["answer"] == "C"
    assert mcp_authoring.accept_quiz(json.dumps([q]))[0][0]["answer"] == "C"
    with pytest.raises(ToolError, match="at most"):
        mcp_authoring.accept_quiz([q] * 11)


@pytest.mark.parametrize("change,message", [
    ({"question": "Why? " * 30}, "keep it under 100"),
    ({"options": {"A": "x" * 61, "B": "2", "C": "3", "D": "4"}}, "option A is over 60"),
])
def test_quiz_keeps_to_the_limits_the_brief_states(change: dict, message: str) -> None:
    # Seen live: a 300-character question and a 500-character option were accepted.
    q = {"question": "q?", "options": {"A": "1", "B": "2", "C": "3", "D": "4"}, "answer": "C",
         "explanation": "Because."}
    items, problems = mcp_authoring.accept_quiz([{**q, **change}])
    assert items == [] and message in problems[0]


def test_quiz_drops_a_repeated_question() -> None:
    q = {"question": "What is 2 + 2?", "options": {"A": "4", "B": "3", "C": "5", "D": "6"}, "answer": "A",
         "explanation": "Two and two make four."}
    items, problems = mcp_authoring.accept_quiz([q, {**q, "question": "what is  2 + 2?"}])
    assert len(items) == 1 and problems == ["Q2: the same question is asked twice"]


@pytest.mark.asyncio
async def test_server_engine_is_opt_in(monkeypatch: pytest.MonkeyPatch, server: MCPServer) -> None:
    """With MCP_LESSON_ENGINE=server the old generator path runs (here: the forbidden stub)."""
    calls = []

    async def fake(*args: Any, **kwargs: Any) -> dict:
        calls.append(args)
        return {"lesson_id": None, "title": "T", "steps": [], "quizzes": []}

    monkeypatch.setattr(mcp_lessons, "make_lesson", fake)
    monkeypatch.setenv("MCP_LESSON_ENGINE", "server")
    async with Client(server) as client:
        result = await client.call_tool("generate_lesson", {"topic": "bubble sort"})
    assert result.structured_content["engine"] == "server" and len(calls) == 1


@pytest.mark.asyncio
async def test_unreachable_database_cannot_hold_up_the_brief(monkeypatch: pytest.MonkeyPatch,
                                                             server: MCPServer) -> None:
    import asyncio
    import time

    async def hang(_key: str) -> None:
        await asyncio.sleep(60)

    async def hang_many(_keys: list[str]) -> None:
        await asyncio.sleep(60)

    monkeypatch.setattr(lesson_cache, "peek_lesson", hang)
    monkeypatch.setattr(lesson_cache, "peek_lessons", hang_many)
    monkeypatch.setattr(mcp_authoring, "CACHE_LOOKUP_SECONDS", 0.2)
    started = time.monotonic()
    async with Client(server) as client:
        result = await client.call_tool("generate_lesson", {"topic": "bubble sort"})
    assert result.structured_content["status"] == "write_lesson"
    assert time.monotonic() - started < 5


# ── Figures drawn by the calling model ───────────────────────────────

PUMP = {
    "name": "hand pump", "width": 300, "height": 320,
    "anchors": {"barrel": [150, 200], "handle": [150, 30], "piston": [150, 119], "hose": [230, 288],
                "valve": [150, 286], "base": [150, 300]},
    "defaults": ["barrel", "handle", "piston", "hose", "valve"],
    "labels": {"Barrel": "barrel", "Plunger": "piston", "Hose": "hose"},
    "shapes": [
        {"op": "rect", "at": [120, 90], "size": [60, 200], "role": "structure", "fill": True},
        {"op": "rect", "at": [124, 110], "size": [52, 18], "role": "process", "fill": True, "part": "plunger"},
        {"op": "line", "from": [150, 30], "to": [150, 110], "role": "ink", "w": 3, "part": "plunger"},
        {"op": "line", "from": [110, 30], "to": [190, 30], "role": "ink", "w": 4, "part": "plunger"},
        {"op": "tube", "points": [[176, 280], [210, 290], [250, 285]], "width": 10, "role": "process", "fill": True},
        {"op": "circle", "at": [150, 286], "r": 5, "role": "highlight", "fill": True},
        {"op": "rect", "at": [100, 290], "size": [100, 14], "role": "muted", "fill": True},
        {"op": "line", "from": [120, 150], "to": [180, 150], "role": "muted", "w": 1},
        {"op": "line", "from": [120, 190], "to": [180, 190], "role": "muted", "w": 1},
        {"op": "line", "from": [120, 230], "to": [180, 230], "role": "muted", "w": 1},
        {"op": "circle", "at": [150, 250], "r": 4, "role": "water", "fill": True, "part": "air"},
        {"op": "circle", "at": [250, 285], "r": 6, "role": "ink"},
    ],
    "motion": {"period": 3, "motions": [
        {"part": "plunger", "type": "slide", "by": [0, 90]},
        {"part": "air", "type": "travel", "path": [[150, 250], [150, 280], [210, 290], [248, 285]]},
    ]},
}

PUMP_LESSON = {
    "title": "Hand pump",
    "scenes": [{"scene_title": "The pump", "steps": [
        {"narration": "A hand pump pushes air with a plunger inside a barrel.",
         "blocks": [{"block": "heading", "text": "Hand pump"},
                    {"block": "diagram", "kind": "figure", "glyph": "hand_pump", "caption": "Hand pump",
                     "width": 300, "height": 320,
                     "items": [{"type": "rect", "x": 120, "y": 90, "w": 60, "h": 200,
                                "stroke": "structure", "fill": "structure"},
                               {"type": "rect", "x": 124, "y": 110, "w": 52, "h": 18,
                                "stroke": "process", "fill": "process"},
                               {"type": "line", "x1": 150, "y1": 30, "x2": 150, "y2": 110, "stroke": "ink"}],
                     "labels": [{"text": "Barrel", "x": 150, "y": 200}, {"text": "Plunger", "x": 150, "y": 120}]}]},
        {"narration": "Pushing the plunger squeezes the air out through the hose.",
         "blocks": [{"block": "bullet", "text": "Plunger squeezes air"}]},
    ]}],
}

PNG_MAGIC = bytes([0x89, 0x50, 0x4E, 0x47, 0x0D, 0x0A, 0x1A, 0x0A])


def _pump_req() -> dict:
    return mcp_authoring.normalize_request("how a hand pump works", "18-25", "beginner", "short", "english")


def _diagrams(lesson: dict) -> list[dict]:
    return [b for s in lesson["steps"] for b in s.get("blocks") or [] if b.get("block") == "diagram"]


@pytest.mark.asyncio
async def test_draw_figure_hands_over_sir_jees_drawing_rules(server: MCPServer) -> None:
    async with Client(server) as client:
        figure = await client.call_tool("draw_figure", {"topic": "how a bicycle pump works",
                                                        "subject": "bicycle pump", "labels": ["Valve"]})
        stock = await client.call_tool("draw_figure", {"topic": "how a lever lifts a rock", "subject": "lever"})
        computed = await client.call_tool("draw_figure", {"topic": "bubble sort"})
        trace = await client.call_tool("draw_figure", {"topic": "tower of hanoi moves", "kind": "trace"})
        bad = await client.call_tool("draw_figure", {"topic": "x", "kind": "trace"})
    brief = figure.structured_content
    assert brief["status"] == "draw_figure" and brief["kind"] == "figure"
    assert "SHAPE OPS" in brief["instructions"] and '"Valve"' in brief["instructions"]
    assert "check_figure" in brief["instructions"] and brief["figure_entry"]["for"] == "bicycle pump"
    # Stock art already moves and was reviewed: the caller is told to use it, not to draw.
    assert stock.structured_content["status"] == "stock" and stock.structured_content["glyph"] == "lever"
    assert stock.structured_content["instructions"] == ""
    assert computed.structured_content["status"] == "computed"
    assert computed.structured_content["figure_entry"]["library"] == "bubble sort"
    assert trace.structured_content["kind"] == "trace"
    assert trace.structured_content["status"] in ("draw_figure", "computed")
    assert bad.is_error


@pytest.mark.asyncio
async def test_check_figure_shows_the_caller_its_own_drawing(server: MCPServer) -> None:
    import base64

    async with Client(server) as client:
        good = await client.call_tool("check_figure", {"spec": PUMP, "subject": "hand pump"})
        broken = await client.call_tool("check_figure", {"spec": {"width": 300, "height": 300, "shapes": []}})
        run = await client.call_tool("check_figure", {"spec": {
            "name": "swap", "items": [{"id": "a", "text": "5", "at": [0, 0], "kind": "cell"},
                                      {"id": "b", "text": "2", "at": [1, 0], "kind": "cell"}],
            "links": [], "steps": [{"say": "5 > 2, so they swap.", "move": {"a": [1, 0], "b": [0, 0]}},
                                   {"say": "Sorted.", "mark": {"a": "done", "b": "done"}}]}})
    report = good.structured_content
    assert report["usable"] is True and report["moves"] is True and report["has_picture"] is True
    image = [c for c in good.content if c.type == "image"]
    assert image and image[0].mime_type == "image/png"
    assert base64.b64decode(image[0].data)[:8] == PNG_MAGIC
    assert broken.structured_content["usable"] is False
    assert "REJECTED" in broken.content[0].text
    assert run.structured_content["kind"] == "trace" and "Replay" in run.content[0].text


def test_a_drawn_figure_fills_the_lessons_figure_block() -> None:
    lesson = copy.deepcopy(PUMP_LESSON)
    lesson["figures"] = [{"for": "hand pump", "spec": copy.deepcopy(PUMP)}]
    result, notes = mcp_authoring.accept_lesson(_pump_req(), False, lesson)
    (figure,) = _diagrams(result)
    assert figure["glyph_wanted"] == "hand_pump"
    assert figure["glyph_spec"]["name"] == "live_hand_pump" and "motion" in figure["glyph_spec"]
    assert {lab["text"]: lab.get("part") for lab in figure["labels"]} == {"Barrel": "barrel", "Plunger": "piston"}
    assert not any("Unknown glyph" in n or "has no drawing" in n for n in notes)


def test_an_undrawn_figure_keeps_its_items_and_says_so() -> None:
    result, notes = mcp_authoring.accept_lesson(_pump_req(), False, copy.deepcopy(PUMP_LESSON))
    (figure,) = _diagrams(result)
    assert not figure.get("glyph_spec")
    assert any("has no drawing" in n and "draw_figure" in n for n in notes)


def test_a_figure_without_a_block_is_placed_where_the_lesson_says() -> None:
    lesson = copy.deepcopy(PUMP_LESSON)
    del lesson["scenes"][0]["steps"][0]["blocks"][1]   # no figure block at all
    spec = {**copy.deepcopy(PUMP), "subject": "hand pump", "caption": "A hand pump at work"}
    lesson["figures"] = [{"step": 1, "spec": spec}]
    result, _ = mcp_authoring.accept_lesson(_pump_req(), False, lesson)
    placed = [b for b in _diagrams(result) if b.get("glyph_spec")]
    assert len(placed) == 1 and placed[0]["caption"] == "A hand pump at work"
    assert placed[0] in result["steps"][1]["blocks"]


def test_a_tracer_entry_becomes_an_exact_narrated_scene() -> None:
    lesson = copy.deepcopy(PUMP_LESSON)
    lesson["figures"] = [{"tool": "sort", "args": {"algorithm": "bubble", "values": [5, 1, 4, 2]}, "step": 1}]
    result, _ = mcp_authoring.accept_lesson(_pump_req(), False, lesson)
    assert result["scene_count"] == 2
    told = [s for s in result["steps"] if s["scene"] == 1]
    run = told[0]["blocks"][0]["glyph_spec"]
    assert run["kind"] == "trace" and run["narrated"] is True
    assert all(s.get("animate", {}).get("mode") == "play" for s in told)
    assert "5 > 1" in " ".join(s["narration"] for s in told)


@pytest.mark.parametrize(("figures", "message"), [
    ("nope", "must be a list"),
    ([{"for": "pump"}], 'needs one of "spec"'),
    ([{"tool": "warp_drive", "args": {}}], "refused"),
    ([{"library": "the colour of jazz"}], "no computed run"),
    ([{"for": "hand pump", "spec": {"width": 300, "height": 300, "shapes": []}}], "rejected by the board"),
    ([{"step": 0, "spec": {**PUMP, "motion": None}}], "must move"),
    ([{"tool": "sort", "args": {"algorithm": "bubble", "values": [1, 2]}}] * 5, "at most 4"),
])
def test_unusable_figure_entries_are_refused_with_a_fix(figures: Any, message: str) -> None:
    lesson = copy.deepcopy(PUMP_LESSON)
    if message == "must move":
        del lesson["scenes"][0]["steps"][0]["blocks"][1]
    lesson["figures"] = figures
    with pytest.raises(ToolError, match=message):
        mcp_authoring.accept_lesson(_pump_req(), False, lesson)


@pytest.mark.asyncio
async def test_figures_reach_the_stored_lesson(server: MCPServer, no_ai_credits: dict) -> None:
    lesson = copy.deepcopy(PUMP_LESSON)
    lesson["figures"] = [{"for": "hand_pump", "spec": copy.deepcopy(PUMP)}]
    async with Client(server) as client:
        result = await client.call_tool("submit_lesson", {"topic": "how a hand pump works", "lesson": lesson})
    assert not result.is_error, result.content[0].text
    doc = no_ai_credits[result.structured_content["lesson_id"]]
    (figure,) = _diagrams(doc["lesson"])
    assert figure["glyph_spec"]["name"] == "live_hand_pump"


def test_a_drawing_for_stock_art_is_left_out_with_a_note() -> None:
    lesson = copy.deepcopy(PUMP_LESSON)
    lesson["scenes"][0]["steps"][0]["blocks"][1] = {
        "block": "diagram", "kind": "figure", "glyph": "lever", "placement": "full", "caption": "A lever",
        "labels": [{"text": "Fulcrum", "part": "fulcrum"}]}
    lesson["figures"] = [{"for": "lever", "spec": copy.deepcopy(PUMP)}]
    result, notes = mcp_authoring.accept_lesson(_pump_req(), False, lesson)
    figures = [b for b in _diagrams(result) if b.get("kind") == "figure"]
    assert len(figures) == 1 and figures[0]["glyph"] == "lever"
    assert not (figures[0].get("glyph_spec") or {}).get("name", "").startswith("live_")
    assert any("stock art" in n for n in notes)


# Regressions from the Codex review of the figure path.

def _three_scenes() -> dict:
    def scene(i: int, glyph: str | None) -> dict:
        blocks: list[dict] = [{"block": "heading", "text": f"Part {i}"}]
        if glyph:
            blocks.append({"block": "diagram", "kind": "figure", "glyph": glyph, "caption": glyph.replace("_", " "),
                           "width": 300, "height": 200,
                           "items": [{"type": "rect", "x": 20, "y": 20, "w": 100, "h": 60,
                                      "stroke": "ink", "fill": "none"}],
                           "labels": [{"text": "Box", "x": 70, "y": 50}]})
        return {"scene_title": f"Scene {i}", "steps": [
            {"narration": f"This is part number {i} of the lesson, with its own idea.", "blocks": blocks}]}
    return {"title": "Runs", "scenes": [scene(0, "zorb_run"), scene(1, "quix_run"), scene(2, None)]}


def _scene_order(result: dict) -> list[str]:
    order: list[str] = []
    for step in result["steps"]:
        title = step.get("scene_title") or ""
        if not order or order[-1] != title:
            order.append(title)
    return order


def test_targeted_runs_each_follow_their_own_scene() -> None:
    lesson = _three_scenes()
    lesson["figures"] = [
        {"for": "zorb run", "tool": "sort", "args": {"algorithm": "bubble", "values": [4, 3, 2, 1]}},
        {"for": "quix run", "tool": "sort", "args": {"algorithm": "selection", "values": [9, 7, 8]}},
    ]
    req = mcp_authoring.normalize_request("ordering things", "18-25", "beginner", "short", "english")
    result, _ = mcp_authoring.accept_lesson(req, False, lesson)
    order = _scene_order(result)
    assert order[0] == "Scene 0" and order[2] == "Scene 1" and order[4] == "Scene 2", order
    assert result["scene_count"] == 5


def test_step_means_the_callers_own_step_even_after_other_runs() -> None:
    lesson = _three_scenes()
    lesson["figures"] = [
        {"for": "zorb run", "tool": "sort", "args": {"algorithm": "bubble", "values": [4, 3, 2, 1]}},
        {"tool": "sort", "args": {"algorithm": "selection", "values": [9, 7, 8]}, "step": 2},
    ]
    req = mcp_authoring.normalize_request("ordering things", "18-25", "beginner", "short", "english")
    result, _ = mcp_authoring.accept_lesson(req, False, lesson)
    order = _scene_order(result)
    assert order.index("Scene 2") < len(order) - 1, order        # the stepped run comes AFTER scene 2
    assert order[order.index("Scene 2") + 1] not in ("Scene 0", "Scene 1", "Scene 2")


@pytest.mark.parametrize(("shape", "message"), [
    ({"op": [], "role": "ink"}, "unknown op"),
    ({"op": "line", "role": [], "from": [1, 1], "to": [9, 9]}, "unknown role"),
    ({"op": "zigzag", "role": "ink", "from": 20, "to": 280, "y": 100, "amp": 10, "teeth": 99999}, "teeth"),
    ({"op": "curve", "role": "ink", "points": [[10 + i % 200, 50] for i in range(500)]}, "at most"),
    ({"op": "line", "role": "ink", "from": [1, 1], "to": [9, 9], "w": 5000}, "stroke width"),
    ({"op": "arc", "role": "ink", "at": [100, 100], "r": 40, "deg": [0, 99999]}, "two turns"),
])
def test_hostile_shapes_are_problems_not_crashes_or_huge_renders(shape: dict, message: str) -> None:
    import time

    spec = copy.deepcopy(PUMP)
    spec["shapes"] = [shape] + spec["shapes"]
    started = time.monotonic()
    report = mcp_authoring.check_figure(spec, "hand pump")
    assert time.monotonic() - started < 3
    assert any(message in p for p in report["problems"]), report["problems"]


# Regressions from the Haiku client runs.

@pytest.mark.asyncio
async def test_a_stored_lesson_is_kept_unless_the_caller_asks_to_replace_it(server: MCPServer,
                                                                           no_ai_credits: dict) -> None:
    first = copy.deepcopy(LESSON)
    second = copy.deepcopy(LESSON)
    second["title"] = "Bubble Sort, second try"
    args = {"topic": "bubble sort"}
    async with Client(server) as client:
        one = (await client.call_tool("submit_lesson", {**args, "lesson": first})).structured_content
        two = await client.call_tool("submit_lesson", {**args, "lesson": second})
        key = one["lesson_id"]
        assert no_ai_credits[key]["lesson"]["title"] == "Bubble Sort"
        assert two.structured_content["lesson_id"] == key and "KEPT" in two.content[0].text
        three = await client.call_tool("submit_lesson", {**args, "lesson": second, "replace": True})
    assert not three.is_error
    assert no_ai_credits[key]["lesson"]["title"] == "Bubble Sort, second try"


@pytest.mark.asyncio
async def test_a_cache_hit_says_there_is_nothing_to_write_and_fresh_skips_it(server: MCPServer) -> None:
    async with Client(server) as client:
        await client.call_tool("submit_lesson", {"topic": "bubble sort", "lesson": copy.deepcopy(LESSON)})
        hit = await client.call_tool("generate_lesson", {"topic": "bubble sort"})
        fresh = await client.call_tool("generate_lesson", {"topic": "bubble sort", "fresh": True})
    assert hit.structured_content["status"] == "ready"
    assert "Nothing to write" in hit.content[0].text and "fresh=true" in hit.structured_content["next_step"]
    assert fresh.structured_content["status"] == "write_lesson"


def test_a_live_prefixed_name_neither_doubles_nor_misses_its_block() -> None:
    lesson = copy.deepcopy(PUMP_LESSON)
    spec = {**copy.deepcopy(PUMP), "name": "live_hand_pump"}
    lesson["figures"] = [{"for": "live_hand_pump", "spec": spec}]
    result, notes = mcp_authoring.accept_lesson(_pump_req(), False, lesson)
    (figure,) = _diagrams(result)
    assert figure["glyph_spec"]["name"] == "live_hand_pump"
    assert not any("no figure block" in n for n in notes)


def test_runs_for_the_same_scene_keep_the_order_they_were_submitted() -> None:
    lesson = _three_scenes()
    lesson["figures"] = [{"library": "bubble sort", "step": 0}, {"for": "zorb run", "library": "merge sort"}]
    req = mcp_authoring.normalize_request("ordering things", "18-25", "beginner", "short", "english")
    result, _ = mcp_authoring.accept_lesson(req, False, lesson)
    names = [b["glyph_spec"]["name"] for s in result["steps"] for b in s.get("blocks") or []
             if (b.get("glyph_spec") or {}).get("kind") == "trace"]
    assert "bubble" in names[0] and "merge" in names[1], names


@pytest.mark.asyncio
async def test_find_cached_many_is_one_query_in_request_order(no_ai_credits: dict,
                                                              monkeypatch: pytest.MonkeyPatch) -> None:
    queries: list[list[str]] = []
    real = lesson_cache.peek_lessons

    async def counting(keys: list[str]) -> dict[str, dict]:
        queries.append(keys)
        return await real(keys)

    monkeypatch.setattr(lesson_cache, "peek_lessons", counting)
    reqs = [mcp_authoring.normalize_request("bubble sort", "18-25", "beginner", length, "english")
            for length in ("short", "micro")]
    no_ai_credits[mcp_authoring.client_key(reqs[1], True)] = {"lesson": {"title": "Micro", "steps": []}}
    found = await mcp_authoring.find_cached_many(reqs, True)
    assert len(queries) == 1
    assert found[0] is None and found[1]["title"] == "Micro"


@pytest.mark.asyncio
async def test_a_failing_database_means_not_cached(monkeypatch: pytest.MonkeyPatch) -> None:
    async def broken(_keys: list[str]) -> dict:
        raise RuntimeError("database down")

    monkeypatch.setattr(lesson_cache, "peek_lessons", broken)
    req = mcp_authoring.normalize_request("bubble sort", "18-25", "beginner", "short", "english")
    assert await mcp_authoring.find_cached_many([req, req], False) == [None, None]


def _bare_figure_lesson(glyph: str) -> dict:
    """PUMP_LESSON with the figure block as an MCP author first wrote it: a name, no items."""
    lesson = copy.deepcopy(PUMP_LESSON)
    block = lesson["scenes"][0]["steps"][0]["blocks"][1]
    for key in ("items", "width", "height"):
        block.pop(key)
    block["glyph"] = glyph
    block["labels"] = [{"text": "Barrel", "part": "barrel"}, {"text": "Plunger", "part": "piston"}]
    return lesson


def test_a_figure_block_naming_the_callers_drawing_needs_no_items_of_its_own() -> None:
    # Seen live: such a block became three bullet points and the drawing was
    # placed on another step ("no figure block names 'double_circulation'").
    lesson = {**_bare_figure_lesson("hand_pump"), "figures": [{"for": "hand_pump", "spec": PUMP}]}
    result, notes = mcp_authoring.accept_lesson(_pump_req(), False, lesson)
    figures = [b for b in _diagrams(result) if b.get("kind") == "figure"]
    assert len(figures) == 1 and "barrel" in figures[0]["glyph_spec"]["anchors"]
    assert not any("salvage" in n or "no figure block names" in n or "Unknown glyph" in n for n in notes)
    # The labels point at the drawing's parts, with the anchors as fallback positions.
    assert {(lb["text"], lb.get("part")) for lb in figures[0]["labels"]} >= {("Barrel", "barrel")}


def test_a_figure_block_naming_nothing_drawable_is_refused_with_the_fix() -> None:
    with pytest.raises(ToolError, match=r"'hand_pump' name no stock glyph and no drawing of yours"):
        mcp_authoring.accept_lesson(_pump_req(), False, _bare_figure_lesson("hand_pump"))


@pytest.mark.parametrize("top_level", [False, True])
def test_steps_animate_the_callers_own_stages(top_level: bool) -> None:
    # Seen live: "filling" was swapped for the stock heart's "diastole" and
    # "ejection" was dropped, because the drawing joined the lesson only after
    # its steps' "animate" had been checked.
    spec = copy.deepcopy(PUMP)
    states = [{"name": "filling"}, {"name": "ejection"}]
    if top_level:
        spec["states"] = ["filling", "ejection"]
    else:
        spec["motion"]["states"] = states
    spec["motion"]["motions"][0]["states"] = ["filling"]
    spec["motion"]["motions"][1]["states"] = ["ejection"]
    lesson = {**_bare_figure_lesson("hand_pump"), "figures": [{"for": "hand_pump", "spec": spec}]}
    steps = lesson["scenes"][0]["steps"]
    steps[0]["animate"] = {"state": "filling"}
    steps[1]["animate"] = {"state": "ejection"}
    result, _ = mcp_authoring.accept_lesson(_pump_req(), False, lesson)
    assert [s.get("animate", {}).get("state") for s in result["steps"]] == ["filling", "ejection"]
    figure = next(b for b in _diagrams(result) if b.get("kind") == "figure")
    assert [s["name"] for s in figure["glyph_spec"]["motion"]["states"]] == ["filling", "ejection"]
    assert "drawn_states" not in figure


@pytest.mark.asyncio
async def test_a_cleaner_resubmit_replaces_a_repaired_lesson_without_replace(server: MCPServer,
                                                                             no_ai_credits: dict) -> None:
    # Seen live: a first submit the validator had to repair was stored, and every
    # fixed version after it came back "KEPT" until the author passed replace=true.
    rough = copy.deepcopy(LESSON)
    rough["scenes"][0]["steps"][0]["blocks"] += [
        {"block": "diagram", "kind": "compare", "caption": "A table with no rows"},
        {"block": "diagram", "kind": "axes", "caption": "A graph with no data"},
    ]
    rough["title"] = "Bubble Sort, rough"
    args = {"topic": "bubble sort"}
    async with Client(server) as client:
        one = await client.call_tool("submit_lesson", {**args, "lesson": rough})
        key = one.structured_content["lesson_id"]
        rough_repairs = no_ai_credits[key]["repairs"]
        again = await client.call_tool("submit_lesson", {**args, "lesson": copy.deepcopy(rough)})
        clean = await client.call_tool("submit_lesson", {**args, "lesson": copy.deepcopy(LESSON)})
    assert "KEPT" in again.content[0].text
    assert "replaced the stored one" in clean.content[0].text
    assert no_ai_credits[key]["lesson"]["title"] == "Bubble Sort"
    assert no_ai_credits[key]["repairs"] < rough_repairs


def test_check_figure_tells_the_author_what_the_cleaner_changed() -> None:
    # Seen live: width 99999 came back "usable, rank 2" with no problems, and a
    # motion on a missing part was dropped without a word.
    wide = {**copy.deepcopy(PUMP), "width": 99999}
    ghost = copy.deepcopy(PUMP)
    ghost["motion"]["motions"].append({"part": "ghost", "type": "rotate"})
    ghost["anchors"]["bad"] = ["a", "b"]
    assert mcp_authoring.check_figure(copy.deepcopy(PUMP), "hand pump")["problems"] == []
    assert "cropped it" in " ".join(mcp_authoring.check_figure(wide, "hand pump")["problems"])
    problems = " ".join(mcp_authoring.check_figure(ghost, "hand pump")["problems"])
    assert "'ghost' was dropped" in problems and "anchors bad were dropped" in problems


def test_shortened_and_retyped_text_is_reported_and_counted() -> None:
    # Seen live: these were changed silently, so repairs stayed 0 and a fixed
    # resubmit could not be recognised as the cleaner one.
    lesson = copy.deepcopy(LESSON)
    blocks = lesson["scenes"][0]["steps"][0]["blocks"]
    blocks.append({"block": "heading", "text": "A heading that goes on and on well past the sixty character limit"})
    blocks.append({"block": "callout", "text": "Remember this."})
    _, notes = mcp_authoring.accept_lesson(mcp_authoring.normalize_request("bubble sort", "18-25", "beginner",
                                                                           "short", "english"), False, lesson)
    joined = " ".join(notes)
    assert "was cut to 60" in joined and "'callout'" in joined


def _quiz_lesson(**change: Any) -> dict:
    lesson = _with_quiz([0])
    lesson["quizzes"][0]["questions"][0].update(change)
    return lesson


@pytest.mark.parametrize("change,message", [
    ({"question": "Why? " * 30}, "keep it under 100"),
    ({"explanation": "Because. " * 40}, "one sentence"),
])
def test_submit_lesson_keeps_the_submit_quiz_rules(change: dict, message: str) -> None:
    # Seen live: submit_quiz refused these, submit_lesson stored them as sent.
    req = mcp_authoring.normalize_request("bubble sort", "18-25", "beginner", "short", "english")
    with pytest.raises(ToolError, match=message):
        mcp_authoring.accept_lesson(req, True, _quiz_lesson(**change))


def test_unknown_diagram_kind_and_overfull_compare_are_noted() -> None:
    lesson = copy.deepcopy(LESSON)
    blocks = lesson["scenes"][0]["steps"][0]["blocks"]
    blocks.append({"block": "diagram", "kind": "compare", "caption": "Sorts", "columns": [
        {"header": "Bubble", "rows": ["a", "b", "c", "d", "e"]}, {"header": "Merge", "rows": ["f", "g"]}]})
    blocks.append({"block": "diagram", "kind": "bogus", "caption": "Odd", "items": [
        {"type": "rect", "x": 10, "y": 10, "w": 50, "h": 30}]})
    req = mcp_authoring.normalize_request("bubble sort", "18-25", "beginner", "short", "english")
    _, notes = mcp_authoring.accept_lesson(req, False, lesson)
    joined = " ".join(notes)
    assert "rows after the 4th were dropped" in joined and "'bogus' is not one the board draws" in joined


def test_check_figure_reports_dead_labels_and_motion_off_the_canvas() -> None:
    spec = copy.deepcopy(PUMP)
    spec["labels"]["Ghost"] = "nothere"
    spec["motion"]["motions"].append({"part": "plunger", "type": "slide", "by": [0, 400]})
    problems = " ".join(mcp_authoring.check_figure(spec, "hand pump")["problems"])
    assert "'Ghost' -> 'nothere' point at no anchor" in problems and "off the" in problems


@pytest.mark.asyncio
async def test_a_bad_prompt_argument_is_invalid_params() -> None:
    from mcp.shared.exceptions import MCPError

    from backend.mcp_server import build_server

    async with Client(build_server()) as client:
        with pytest.raises(MCPError, match="takes: question; got: q"):
            await client.get_prompt("dry_run", {"q": "sort 3 1 2"})


def _notes_for(lesson: dict) -> str:
    req = mcp_authoring.normalize_request("bubble sort", "18-25", "beginner", "max", "english")
    return " ".join(mcp_authoring.accept_lesson(req, False, lesson)[1])


def test_validator_notes_are_plain_words() -> None:
    # Seen live: "[V2] Typed diagram kind='picture' failed normalization (keys=[...])".
    lesson = copy.deepcopy(LESSON)
    lesson["scenes"][0]["steps"][1]["blocks"].append({"block": "diagram", "kind": "picture", "caption": "Parts",
        "tiles": [{"icon": "zzzqq", "text": "Thing"}, {"icon": "heart", "text": "Heart"}]})
    notes = _notes_for(lesson)
    assert "[V2]" not in notes and "keys=" not in notes
    assert "icon 'zzzqq' for 'Thing' is not one Sir Jee has" in notes
    assert "had no diagram, so Sir Jee added a tree" in notes


def test_the_gear_the_brief_mentions_is_an_icon() -> None:
    from backend.models.icons import resolve_icon

    assert resolve_icon("gear") == resolve_icon("engine") == "settings"


def test_animate_mistakes_are_noted() -> None:
    lesson = copy.deepcopy(LESSON)
    lesson["scenes"][0]["steps"][0]["blocks"].append(
        {"block": "diagram", "kind": "figure", "glyph": "four_stroke_engine", "caption": "Engine"})
    lesson["scenes"][0]["steps"][1]["animate"] = {"state": "power"}          # right: no note
    lesson["scenes"][1]["steps"][0]["animate"] = {"state": "power"}          # scene with no moving figure
    notes = _notes_for(lesson)
    assert "step 2" not in notes and "step 3: animate 'power' is on a step whose scene has no moving figure" in notes
    lesson["scenes"][0]["steps"][1]["animate"] = {"state": "nonexistent"}
    assert "step 2: animate 'nonexistent' names a stage no figure here has" in _notes_for(lesson)


@pytest.mark.parametrize("step", [99, -1])
def test_a_figure_step_outside_the_lesson_is_refused(step: int) -> None:
    lesson = {**copy.deepcopy(LESSON),
              "figures": [{"tool": "sort", "args": {"algorithm": "bubble", "values": [5, 1, 4, 2]}, "step": step}]}
    with pytest.raises(ToolError, match="is not a step of this lesson"):
        _notes_for(lesson)


def test_check_figure_notes_period_and_unknown_stages() -> None:
    spec = copy.deepcopy(PUMP)
    spec["motion"]["period"] = 60
    spec["motion"]["motions"][0]["states"] = ["a", "b"]
    problems = " ".join(mcp_authoring.check_figure(spec, "hand pump")["problems"])
    assert "period 60 s is outside 2-8 s" in problems and "names stage(s) a, b" in problems
