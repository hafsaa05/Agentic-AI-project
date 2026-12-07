"""Check shared learner styles and the MCP teaching prompt contract."""

from __future__ import annotations

import os
from pathlib import Path
import subprocess
import sys
from typing import get_args

from mcp.client import Client
from mcp.server.mcpserver import MCPServer
import pytest


AGE_ERROR = (
    "age must be a number of years (1-120) or one of "
    "1-5, 6-10, 10-18, 18-25, 18-40, 40-60, 60+"
)
LEVEL_ERROR = "level must be beginner, intermediate or advanced"


@pytest.mark.parametrize(
    ("age", "expected"),
    [
        (1, "1-5"), (5, "1-5"), (6, "6-10"), (9, "6-10"),
        (10, "10-18"), (17, "10-18"), (18, "18-25"), (25, "18-25"),
        (26, "18-40"), (40, "18-40"), (41, "40-60"), (60, "40-60"),
        (61, "60+"), (120, "60+"), ("7", "6-10"), ("7 years", "6-10"),
        ("age 15", "10-18"), ("60 +", "60+"), ("6–10", "6-10"),
        (" 6 - 10 ", "6-10"), (" 7 years ", "6-10"),
        ("1-5", "1-5"), ("6-10", "6-10"), ("10-18", "10-18"),
        ("18-25", "18-25"), ("18-40", "18-40"), ("40-60", "40-60"),
        ("60+", "60+"),
    ],
)
def test_age_group_for(age: str | int, expected: str) -> None:
    from backend.learner_levels import age_group_for

    assert age_group_for(age) == expected


@pytest.mark.parametrize("age", [0, -3, 121, "teen", "", "abc", "-3", "7.5", "7 or 8"])
def test_age_group_for_rejects_invalid_age(age: str | int) -> None:
    from backend.learner_levels import age_group_for

    with pytest.raises(ValueError) as error:
        age_group_for(age)
    assert str(error.value) == AGE_ERROR


@pytest.mark.parametrize(
    ("level", "expected"),
    [
        (None, "beginner"), ("", "beginner"), ("  ", "beginner"),
        ("beginner", "beginner"), ("INTERMEDIATE", "intermediate"),
        ("Advanced", "advanced"), (" Intermediate ", "intermediate"),
    ],
)
def test_level_for(level: str | None, expected: str) -> None:
    from backend.learner_levels import level_for

    assert level_for(level) == expected


def test_level_for_rejects_unknown_level() -> None:
    from backend.learner_levels import level_for

    with pytest.raises(ValueError, match=LEVEL_ERROR):
        level_for("expert")


def test_build_explain_like_age_exact_text() -> None:
    from backend.mcp_prompts import build_explain_like_age

    expected = "\n".join([
        "Explain bubble sort to a learner aged 7 (age group 6-10, intermediate level).",
        "Style for this age group: simple concepts, relatable examples, curiosity-driven, fun tone.",
        "Depth for this level: build on basics, introduce nuance, some technical vocabulary.",
        "If the topic involves a procedure (an algorithm, a calculation, balancing an equation, "
        "a formula with numbers), first call a Sir Jee tool (trace_algorithm, balance_equation, "
        "molar_mass; list_trace_tools shows the arguments) with a small concrete example, then "
        "explain the returned steps. Do not compute the steps yourself.",
        "Keep it short, use one everyday analogy suited to the age group, and end with one "
        "quick check question for the learner.",
    ])
    assert build_explain_like_age("  bubble   sort ", "7", "Intermediate") == expected


def test_explain_preserves_stripped_age_text_and_defaults_level() -> None:
    from backend.mcp_prompts import build_explain_like_age

    text = build_explain_like_age("fractions", "  age 15  ")
    assert text.splitlines()[0] == (
        "Explain fractions to a learner aged age 15 (age group 10-18, beginner level)."
    )


@pytest.mark.parametrize(
    ("topic", "message"),
    [(" \t\n", "topic is empty"), ("x" * 201, "topic is too long (max 200 characters)")],
)
def test_explain_rejects_invalid_topic(topic: str, message: str) -> None:
    from backend.mcp_prompts import build_explain_like_age

    with pytest.raises(ValueError) as error:
        build_explain_like_age(topic, "7")
    assert str(error.value) == message


@pytest.mark.parametrize(("age", "level", "message"), [("0", "beginner", AGE_ERROR), ("7", "expert", LEVEL_ERROR)])
def test_explain_propagates_learner_validation(age: str, level: str, message: str) -> None:
    from backend.mcp_prompts import build_explain_like_age

    with pytest.raises(ValueError) as error:
        build_explain_like_age("fractions", age, level)
    assert str(error.value) == message


def test_topic_length_limit_includes_200_characters() -> None:
    from backend.mcp_prompts import build_explain_like_age

    assert build_explain_like_age("x" * 200, "7").startswith("Explain " + "x" * 200)


def test_build_dry_run_exact_text() -> None:
    from backend.mcp_prompts import build_dry_run

    assert build_dry_run("Sort 3, 1, 2") == (
        "Question: Sort 3, 1, 2\n\n"
        "Pick the matching Sir Jee tool (list_trace_tools shows every tool and its arguments), "
        "call it, then walk through the returned steps in order in plain words. Do not recompute "
        "or change any step. If the tool returns an error, fix the arguments as the message says "
        "and try once more."
    )


@pytest.mark.parametrize(
    ("question", "message"),
    [("", "question is empty"), (" \n\t ", "question is empty"),
     ("x" * 501, "question is too long (max 500 characters)")],
)
def test_dry_run_rejects_invalid_question(question: str, message: str) -> None:
    from backend.mcp_prompts import build_dry_run

    with pytest.raises(ValueError) as error:
        build_dry_run(question)
    assert str(error.value) == message


def test_question_length_limit_includes_500_characters() -> None:
    from backend.mcp_prompts import build_dry_run

    assert build_dry_run("x" * 500).startswith("Question: " + "x" * 500)


def test_lesson_fingerprint_unchanged() -> None:
    from backend import learner_levels, lesson_generator

    assert lesson_generator.AGE_GROUP_GUIDELINES is learner_levels.AGE_GROUP_GUIDELINES
    assert lesson_generator.DIFFICULTY_GUIDELINES is learner_levels.DIFFICULTY_GUIDELINES


def test_learner_group_order_matches_lesson_request() -> None:
    from backend import learner_levels
    from backend.models.requests import LessonRequest

    assert learner_levels.AGE_GROUPS == get_args(LessonRequest.model_fields["age_group"].annotation)
    assert learner_levels.LEVELS == ("beginner", "intermediate", "advanced")


@pytest.fixture
def prompt_server() -> MCPServer:
    from backend.mcp_prompts import register

    server = MCPServer("t")
    register(server)
    return server


@pytest.mark.asyncio
async def test_mcp_prompt_discovery(prompt_server: MCPServer) -> None:
    async with Client(prompt_server) as client:
        prompts = {prompt.name: prompt for prompt in (await client.list_prompts()).prompts}

    assert set(prompts) == {"explain_like_age", "dry_run"}
    assert [(arg.name, arg.required) for arg in prompts["explain_like_age"].arguments] == [
        ("topic", True), ("age", True), ("level", False),
    ]
    assert [(arg.name, arg.required) for arg in prompts["dry_run"].arguments] == [("question", True)]
    assert prompts["explain_like_age"].title == "Explain like I'm <age>"
    assert prompts["explain_like_age"].description == (
        "Explain a topic for a learner of a given age, using Sir Jee's exact dry runs for any procedure."
    )
    assert prompts["dry_run"].description == (
        "Answer a procedural question with Sir Jee's exact step-by-step dry run."
    )


@pytest.mark.asyncio
async def test_mcp_explain_prompt(prompt_server: MCPServer) -> None:
    from backend.learner_levels import AGE_GROUP_GUIDELINES

    async with Client(prompt_server) as client:
        result = await client.get_prompt("explain_like_age", {"topic": "photosynthesis", "age": "8"})

    assert len(result.messages) == 1
    assert result.messages[0].role == "user"
    assert "6-10" in result.messages[0].content.text
    assert AGE_GROUP_GUIDELINES["6-10"] in result.messages[0].content.text


@pytest.mark.asyncio
async def test_mcp_dry_run_prompt(prompt_server: MCPServer) -> None:
    async with Client(prompt_server) as client:
        result = await client.get_prompt("dry_run", {"question": "Balance H2 + O2 -> H2O"})

    assert len(result.messages) == 1
    assert result.messages[0].role == "user"
    assert "Balance H2 + O2 -> H2O" in result.messages[0].content.text
    assert "Do not recompute or change any step." in result.messages[0].content.text


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("name", "arguments", "message"),
    [
        ("explain_like_age", {"topic": "photosynthesis", "age": "0"}, AGE_ERROR),
        ("explain_like_age", {"topic": " ", "age": "8"}, "topic is empty"),
        ("explain_like_age", {"topic": "x" * 201, "age": "8"}, "topic is too long (max 200 characters)"),
        ("explain_like_age", {"topic": "fractions", "age": "8", "level": "expert"}, LEVEL_ERROR),
        ("dry_run", {"question": " "}, "question is empty"),
        ("dry_run", {"question": "x" * 501}, "question is too long (max 500 characters)"),
    ],
)
async def test_mcp_validation_messages_reach_client(
    prompt_server: MCPServer, name: str, arguments: dict[str, str], message: str,
) -> None:
    async with Client(prompt_server) as client:
        with pytest.raises(Exception) as error:
            await client.get_prompt(name, arguments)
    assert message in str(error.value)


def test_mcp_prompts_import_does_not_load_lesson_generator() -> None:
    result = subprocess.run(
        [sys.executable, "-B", "-c",
         "import sys; import backend.mcp_prompts; print('backend.lesson_generator' in sys.modules)"],
        cwd=Path(__file__).resolve().parents[2],
        env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"},
        capture_output=True, text=True, check=True,
    )
    assert result.stdout.strip() == "False"


@pytest.mark.asyncio
async def test_explain_like_age_is_also_a_tool_for_tool_only_clients() -> None:
    from mcp.client import Client
    from mcp.server.mcpserver import MCPServer

    from backend import mcp_prompts

    server = MCPServer("t")
    mcp_prompts.register(server)
    async with Client(server) as client:
        tools = {t.name: t for t in (await client.list_tools()).tools}
        assert tools["explain_like_age"].annotations.read_only_hint is True
        ok = await client.call_tool("explain_like_age", {"topic": "binary search", "age": "9"})
        assert not ok.is_error
        assert ok.content[0].text == mcp_prompts.build_explain_like_age("binary search", "9", "beginner")
        bad = await client.call_tool("explain_like_age", {"topic": "x", "age": "0"})
        assert bad.is_error and "age must be" in bad.content[0].text


def test_guideline_text_is_pinned_because_it_keys_the_lesson_cache() -> None:
    # LESSON_FINGERPRINT hashes these strings, and it keys every cached lesson
    # (and its narration audio). Editing one silently regenerates the whole
    # cache. If you mean to, update the expected text here in the same change.
    from backend import learner_levels

    assert learner_levels.AGE_GROUP_GUIDELINES == {'1-5': 'very simple, concrete, playful language, everyday analogies, short sentences', '6-10': 'simple concepts, relatable examples, curiosity-driven, fun tone', '10-18': 'scientific terminology, processes, real-world applications, engaging', '18-25': 'MDCAT/ECAT exam aspirants; rigorous but relatable, exam-relevant framing, memory hooks and mnemonics, confident encouraging tone', '18-40': 'full complexity, technical depth, professional tone', '40-60': 'clear explanations, practical applications, balanced depth', '60+': 'patient pacing, clear language, relatable context, no jargon'}, "guideline change invalidates the lesson cache"
    assert learner_levels.DIFFICULTY_GUIDELINES == {'beginner': 'foundational concepts, minimal prerequisites, define all terms', 'intermediate': 'build on basics, introduce nuance, some technical vocabulary', 'advanced': 'deep analysis, edge cases, expert-level detail, assume prior knowledge'}, "guideline change invalidates the lesson cache"
