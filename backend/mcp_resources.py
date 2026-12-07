"""Expose skill cards as Markdown resources and the tool catalog as JSON.

The catalog mirrors list_trace_tools, including its arguments and examples.
"""

from __future__ import annotations

import json

from mcp import types
from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ResourceNotFoundError, ToolError

from backend import trace_skills, trace_tools


def catalog() -> list[dict]:
    """Every tracer with its arguments and example, in tool order."""
    return [
        {
            "name": tool.name,
            "does": tool.does,
            "args": tool.args,
            "example_question": tool.example[0],
            "example_args": tool.example[1],
        }
        for tool in trace_tools.TOOLS
    ]


def _index() -> str:
    return "\n".join(f"- skill://{skill.name}: {skill.when}" for skill in trace_skills.skills())


def _card(name: str) -> str:
    skill = trace_skills.find(name)
    if skill is None:
        raise ResourceNotFoundError(f"no skill card called {name!r}; see skill://index")
    return f"# Skill card: {skill.name}\n\nWhen: {skill.when}\n\n{skill.card}"


def register(server: MCPServer) -> None:
    """Register skill resources, the tool catalog and a skill-reading tool."""

    @server.resource(
        "skill://index",
        name="skill-index",
        description="List Sir Jee's skill cards and when to use each one.",
        mime_type="text/markdown",
    )
    def skill_index() -> str:
        return _index()

    @server.resource(
        "skill://{name}",
        description="Read how Sir Jee lays out a kind of procedure on the board.",
        mime_type="text/markdown",
    )
    def skill_card(name: str) -> str:
        return _card(name)

    @server.resource(
        "tools://catalog",
        description="List every Sir Jee tracer with its arguments and an example question and call.",
        mime_type="application/json",
    )
    def tool_catalog() -> str:
        return json.dumps({"tools": catalog()}, ensure_ascii=False, indent=1)

    @server.tool(
        description="Read one of Sir Jee's skill cards: how Sir Jee lays out a kind of procedure "
                    "on the board. Call with name='index' to list them.",
        annotations=types.ToolAnnotations(
            readOnlyHint=True, idempotentHint=True, openWorldHint=False, destructiveHint=False
        ),
    )
    def get_skill_card(name: str) -> str:
        # The index lists cards as resource URIs ("skill://array"); take those too.
        name = name.strip().removeprefix("skill://")
        if name == "index":
            return _index()
        try:
            return _card(name)
        except ResourceNotFoundError as exc:
            raise ToolError(str(exc)) from None
