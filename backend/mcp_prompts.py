"""Build and register teaching prompts without loading the lesson generator."""

from __future__ import annotations

from mcp import types
from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.shared.exceptions import MCPError

from backend.learner_levels import (
    AGE_GROUP_GUIDELINES,
    DIFFICULTY_GUIDELINES,
    age_group_for,
    level_for,
)


def build_explain_like_age(topic: str, age: str, level: str = "beginner") -> str:
    """Build a short explanation request using the shared learner guidelines."""
    topic = " ".join(topic.split())
    if not topic:
        raise ValueError("topic is empty")
    if len(topic) > 200:
        raise ValueError("topic is too long (max 200 characters)")
    age_text = age.strip()
    band = age_group_for(age_text)
    level = level_for(level)
    return "\n".join([
        f"Explain {topic} to a learner aged {age_text} (age group {band}, {level} level).",
        f"Style for this age group: {AGE_GROUP_GUIDELINES[band]}.",
        f"Depth for this level: {DIFFICULTY_GUIDELINES[level]}.",
        "If the topic involves a procedure (an algorithm, a calculation, balancing an equation, "
        "a formula with numbers), first call a Sir Jee tool (trace_algorithm, balance_equation, "
        "molar_mass; list_trace_tools shows the arguments) with a small concrete example, then "
        "explain the returned steps. Do not compute the steps yourself.",
        "Keep it short, use one everyday analogy suited to the age group, and end with one "
        "quick check question for the learner.",
    ])


def build_dry_run(question: str) -> str:
    """Build a procedural question request that preserves the tool's exact steps."""
    if not question.strip():
        raise ValueError("question is empty")
    if len(question) > 500:
        raise ValueError("question is too long (max 500 characters)")
    return (
        f"Question: {question}\n\n"
        "Pick the matching Sir Jee tool (list_trace_tools shows every tool and its arguments), "
        "call it, then walk through the returned steps in order in plain words. Do not recompute "
        "or change any step. If the tool returns an error, fix the arguments as the message says "
        "and try once more."
    )


def register(server: MCPServer) -> None:
    """Register teaching prompts with validation messages visible to MCP clients."""
    @server.prompt(
        name="explain_like_age",
        title="Explain like I'm <age>",
        description=(
            "Explain a topic for a learner of a given age, using Sir Jee's exact dry runs for any procedure."
        ),
    )
    def explain_like_age(topic: str, age: str, level: str = "beginner") -> str:
        try:
            return build_explain_like_age(topic, age, level)
        except ValueError as exc:
            raise MCPError(code=types.INVALID_PARAMS, message=str(exc)) from exc

    @server.prompt(
        name="dry_run",
        description="Answer a procedural question with Sir Jee's exact step-by-step dry run.",
    )
    def dry_run(question: str) -> str:
        try:
            return build_dry_run(question)
        except ValueError as exc:
            raise MCPError(code=types.INVALID_PARAMS, message=str(exc)) from exc

    # Prompts are a menu a person picks from; clients that only call tools
    # (headless Claude Code, ChatGPT, most Gemini setups) never see them. The
    # same brief as a tool lets the model fetch it on its own.
    @server.tool(
        name="explain_like_age",
        title="Teaching brief for a learner's age",
        description=(
            "Get a teaching brief for explaining a topic to a learner of a given age "
            "(a number of years or an age group like 6-10) and level (beginner, "
            "intermediate, advanced). Follow the brief in your answer."
        ),
        annotations=types.ToolAnnotations(
            readOnlyHint=True, idempotentHint=True, openWorldHint=False, destructiveHint=False
        ),
    )
    def explain_like_age_tool(topic: str, age: str, level: str = "beginner") -> str:
        try:
            return build_explain_like_age(topic, age, level)
        except ValueError as exc:
            raise ToolError(str(exc)) from None
