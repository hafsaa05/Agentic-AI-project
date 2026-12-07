"""Exercise skill cards and the tool catalog through MCP clients."""

from __future__ import annotations

import json

from mcp.client import Client
from mcp.server.mcpserver import MCPServer
import pytest

from backend import trace_skills, trace_tools


@pytest.fixture
def server() -> MCPServer:
    from backend.mcp_resources import register

    instance = MCPServer("t")
    register(instance)
    return instance


def test_catalog_matches_trace_tool_fields_and_order() -> None:
    from backend.mcp_resources import catalog

    result = catalog()
    assert [entry["name"] for entry in result] == [tool.name for tool in trace_tools.TOOLS]
    for entry, tool in zip(result, trace_tools.TOOLS):
        assert entry == {
            "name": tool.name,
            "does": tool.does,
            "args": tool.args,
            "example_question": tool.example[0],
            "example_args": tool.example[1],
        }


@pytest.mark.asyncio
async def test_resource_discovery(server: MCPServer) -> None:
    async with Client(server) as client:
        resources = {str(resource.uri): resource for resource in (await client.list_resources()).resources}
        templates = (await client.list_resource_templates()).resource_templates
    assert resources["skill://index"].mime_type == "text/markdown"
    assert resources["skill://index"].name == "skill-index"
    assert resources["skill://index"].description
    assert resources["tools://catalog"].mime_type == "application/json"
    assert "skill://{name}" in [str(template.uri_template) for template in templates]


@pytest.mark.asyncio
@pytest.mark.parametrize("skill", trace_skills.skills(), ids=lambda skill: skill.name)
async def test_each_skill_resource_preserves_its_card(server: MCPServer, skill: trace_skills.Skill) -> None:
    async with Client(server) as client:
        result = await client.read_resource(f"skill://{skill.name}")
    content = result.contents[0]
    assert content.mime_type == "text/markdown"
    assert content.text == f"# Skill card: {skill.name}\n\nWhen: {skill.when}\n\n{skill.card}"


@pytest.mark.asyncio
@pytest.mark.parametrize("name", ["Weighted-Graph", "weighted-graph"])
async def test_skill_resource_normalizes_names(server: MCPServer, name: str) -> None:
    async with Client(server) as client:
        result = await client.read_resource(f"skill://{name}")
    skill = trace_skills.find("weighted_graph")
    assert skill is not None
    assert result.contents[0].text.startswith("# Skill card: weighted_graph\n")
    assert skill.card in result.contents[0].text


@pytest.mark.asyncio
async def test_unknown_skill_resource_reports_not_found(server: MCPServer) -> None:
    async with Client(server) as client:
        with pytest.raises(Exception, match="no skill card called 'nope'; see skill://index"):
            await client.read_resource("skill://nope")


@pytest.mark.asyncio
async def test_static_skill_index_takes_precedence_over_card_template(server: MCPServer) -> None:
    async with Client(server) as client:
        result = await client.read_resource("skill://index")
    content = result.contents[0]
    assert content.mime_type == "text/markdown"
    assert content.text.splitlines() == [
        f"- skill://{skill.name}: {skill.when}" for skill in trace_skills.skills()
    ]
    assert len(content.text.splitlines()) == 7
    assert not content.text.startswith("# Skill card: index")


@pytest.mark.asyncio
async def test_tool_catalog_resource_contains_examples(server: MCPServer) -> None:
    from backend.mcp_resources import catalog

    async with Client(server) as client:
        result = await client.read_resource("tools://catalog")
    content = result.contents[0]
    assert content.mime_type == "application/json"
    data = json.loads(content.text)
    assert data == {"tools": catalog()}
    assert [entry["name"] for entry in data["tools"]] == [tool.name for tool in trace_tools.TOOLS]
    for entry, tool in zip(data["tools"], trace_tools.TOOLS):
        assert entry["example_args"] == tool.example[1]


@pytest.mark.asyncio
async def test_skill_card_tool_is_read_only(server: MCPServer) -> None:
    async with Client(server) as client:
        tools = (await client.list_tools()).tools
    tool = next(tool for tool in tools if tool.name == "get_skill_card")
    assert tool.annotations is not None
    assert tool.annotations.read_only_hint is True
    assert tool.annotations.idempotent_hint is True
    assert tool.annotations.open_world_hint is False
    assert tool.annotations.destructive_hint is False


@pytest.mark.asyncio
@pytest.mark.parametrize("name", ["array", "index", "Weighted-Graph", "weighted graph"])
async def test_skill_card_tool_returns_resource_markdown(server: MCPServer, name: str) -> None:
    skill = trace_skills.find(name)
    uri = f"skill://{skill.name}" if skill else "skill://index"
    async with Client(server) as client:
        result = await client.call_tool("get_skill_card", {"name": name})
        resource = await client.read_resource(uri)
    assert not result.is_error
    assert result.content[0].text == resource.contents[0].text


@pytest.mark.asyncio
async def test_unknown_skill_card_tool_returns_actionable_error(server: MCPServer) -> None:
    async with Client(server) as client:
        result = await client.call_tool("get_skill_card", {"name": "nope"})
    assert result.is_error
    assert "no skill card called 'nope'; see skill://index" in result.content[0].text


@pytest.mark.asyncio
@pytest.mark.parametrize("uri", ["skill://..%2F..%2Fetc", "skill://../x"])
async def test_skill_resource_rejects_path_traversal(server: MCPServer, uri: str) -> None:
    async with Client(server) as client:
        with pytest.raises(Exception):
            await client.read_resource(uri)
