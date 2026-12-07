"""Exercise Sir Jee's MCP contract through in-memory and stdio clients."""

from __future__ import annotations

import os
import asyncio
import json
from pathlib import Path
import sys
import threading
import time

import anyio
from mcp import StdioServerParameters
from mcp.client import Client
from mcp.server.mcpserver.exceptions import ToolError
import pytest

from backend import mcp_server, trace_tools


BUBBLE_ARGS = {"algorithm": "bubble", "values": [5, 2, 9]}


def _enum_values(node: dict, root: dict) -> list:
    """Resolve inline enums, local references, and union schema branches."""
    if "enum" in node:
        return node["enum"]
    if "$ref" in node:
        target = root
        for part in node["$ref"].removeprefix("#/").split("/"):
            target = target[part.replace("~1", "/").replace("~0", "~")]
        return _enum_values(target, root)
    for keyword in ("anyOf", "oneOf", "allOf"):
        for branch in node.get(keyword, []):
            values = _enum_values(branch, root)
            if values:
                return values
    return []


@pytest.mark.asyncio
async def test_tool_discovery_annotations_and_argument_documentation():
    async with Client(mcp_server.server) as client:
        tools = (await client.list_tools()).tools
    assert {tool.name for tool in tools} == {
        "trace_algorithm", "balance_equation", "molar_mass", "list_trace_tools", "get_skill_card",
        "explain_like_age", "generate_lesson", "make_quiz", "submit_lesson", "submit_quiz",
        "draw_figure", "check_figure",
    }
    # The lesson tools may call an LLM (server engine) and write the lesson
    # cache: not read-only, open-world. submit_lesson writes the cache only;
    # everything else is a pure, local computation.
    llm_tools = {"generate_lesson", "make_quiz"}
    for tool in tools:
        assert tool.annotations.idempotent_hint is True
        assert tool.annotations.destructive_hint is False
        if tool.name in llm_tools:
            assert tool.annotations.read_only_hint is False
            assert tool.annotations.open_world_hint is True
        elif tool.name == "submit_lesson":
            assert tool.annotations.read_only_hint is False
            assert tool.annotations.open_world_hint is False
        else:
            assert tool.annotations.read_only_hint is True
            assert tool.annotations.open_world_hint is False
    trace = next(tool for tool in tools if tool.name == "trace_algorithm")
    schema = trace.input_schema
    assert schema["properties"]["args"]["type"] == "object"
    for tool in tools:
        for property_schema in tool.input_schema.get("properties", {}).values():
            encoded = json.dumps(property_schema)
            assert '"anyOf"' not in encoded
            assert '"oneOf"' not in encoded
    assert _enum_values(schema["properties"]["name"], schema) == [
        tool.name for tool in trace_tools.TOOLS
    ]
    assert len(trace.description) <= 2000
    for tool in trace_tools.TOOLS:
        assert tool.name in trace.description
        assert tool.args in schema["properties"]["args"]["description"]


def test_instructions_fit_client_limit():
    assert len(mcp_server.INSTRUCTIONS) < 900


@pytest.mark.asyncio
@pytest.mark.parametrize("tool", trace_tools.TOOLS, ids=lambda tool: tool.name)
async def test_every_tracer_returns_its_exact_example(tool):
    expected = trace_tools.call(tool.name, tool.example[1])
    async with Client(mcp_server.server) as client:
        result = await client.call_tool(
            "trace_algorithm", {"name": tool.name, "args": tool.example[1]}
        )
    assert not result.is_error
    assert result.content[0].text.splitlines()[0] == expected["caption"]
    assert result.structured_content["steps"] == [s["say"] for s in expected["steps"]]
    assert result.structured_content["tool"] == tool.name
    assert set(result.structured_content) == {"tool", "caption", "note", "steps", "last_step"}
    assert result.structured_content["note"] == result.content[0].text.splitlines()[1]


@pytest.mark.asyncio
@pytest.mark.parametrize("tool", trace_tools.TOOLS, ids=lambda tool: tool.name)
async def test_board_is_returned_only_when_requested(tool):
    async with Client(mcp_server.server) as client:
        result = await client.call_tool(
            "trace_algorithm",
            {"name": tool.name, "args": tool.example[1], "include_board": True},
        )
    assert not result.is_error
    expected = trace_tools.call(tool.name, tool.example[1])
    assert json.loads(json.dumps(result.structured_content["board"])) == json.loads(json.dumps(expected))
    assert "trace" not in result.structured_content


@pytest.mark.asyncio
async def test_bubble_sort_explains_comparisons_and_final_order():
    async with Client(mcp_server.server) as client:
        result = await client.call_tool(
            "trace_algorithm", {"name": "sort", "args": BUBBLE_ARGS}
        )
    assert not result.is_error
    text = result.content[0].text
    assert "Pass 1: compare 5 and 2." in text
    assert "5 > 2, so they swap." in text
    assert "the list is sorted: 2, 5, 9" in text


@pytest.mark.asyncio
async def test_comma_separated_values_produce_the_same_steps():
    async with Client(mcp_server.server) as client:
        normal = await client.call_tool(
            "trace_algorithm", {"name": "sort", "args": BUBBLE_ARGS}
        )
        lenient = await client.call_tool(
            "trace_algorithm",
            {"name": "sort", "args": {"algorithm": "bubble", "values": "5, 2, 9"}},
        )
    assert not normal.is_error
    assert not lenient.is_error
    assert lenient.structured_content["steps"] == normal.structured_content["steps"]


@pytest.mark.asyncio
async def test_json_object_string_arguments_work():
    async with Client(mcp_server.server) as client:
        result = await client.call_tool(
            "trace_algorithm",
            {"name": "sort", "args": '{"algorithm":"bubble","values":[5,2,9]}'},
        )
    assert not result.is_error
    assert "5 > 2, so they swap." in result.content[0].text


@pytest.mark.asyncio
@pytest.mark.parametrize("args", ["not json", "[1,2]", "42"])
async def test_invalid_json_arguments_request_an_object(args):
    async with Client(mcp_server.server) as client:
        result = await client.call_tool("trace_algorithm", {"name": "sort", "args": args})
    assert result.is_error
    assert '"args" must be an object' in result.content[0].text


@pytest.mark.parametrize("args", [None, "", " \n\t ", "{}"])
def test_empty_arguments_become_an_empty_object(args):
    assert mcp_server._coerce_args(args) == {}


def test_json_null_is_not_an_argument_object():
    # MCP pre-decodes "null" to None; test the string coercion boundary directly.
    with pytest.raises(ToolError, match='"args" must be an object'):
        mcp_server._coerce_args("null")


@pytest.mark.asyncio
async def test_unknown_tracer_is_rejected():
    async with Client(mcp_server.server) as client:
        result = await client.call_tool("trace_algorithm", {"name": "bogo"})
    assert result.is_error


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "args,message",
    [
        ({"algorithm": "bogus", "values": [1, 2]}, "must be one of bubble"),
        ({"algorithm": "bubble", "values": list(range(50))}, "at most 6 numbers"),
    ],
)
async def test_tracer_errors_keep_the_fix_it_message(args, message):
    async with Client(mcp_server.server) as client:
        result = await client.call_tool("trace_algorithm", {"name": "sort", "args": args})
    assert result.is_error
    assert message in result.content[0].text


@pytest.mark.asyncio
async def test_timeout_allows_the_same_client_to_run_again(monkeypatch):
    def slow_call(name, args):
        time.sleep(1.5)
        return {}

    async with Client(mcp_server.server) as client:
        with monkeypatch.context() as patch:
            patch.setattr(mcp_server, "TRACE_TIMEOUT_SECONDS", 0.2)
            patch.setattr(mcp_server.trace_tools, "call", slow_call)
            result = await client.call_tool(
                "trace_algorithm", {"name": "sort", "args": BUBBLE_ARGS}
            )
            assert result.is_error
            assert "took longer than" in result.content[0].text
        recovered = await client.call_tool(
            "trace_algorithm", {"name": "sort", "args": BUBBLE_ARGS}
        )
        assert not recovered.is_error
        assert "5 > 2, so they swap." in recovered.content[0].text


@pytest.mark.asyncio
async def test_unexpected_exception_hides_internal_details(monkeypatch):
    def broken_call(name, args):
        raise RuntimeError("SECRET-123")

    monkeypatch.setattr(mcp_server.trace_tools, "call", broken_call)
    async with Client(mcp_server.server) as client:
        result = await client.call_tool(
            "trace_algorithm", {"name": "sort", "args": BUBBLE_ARGS}
        )
    assert result.is_error
    assert "SECRET-123" not in result.content[0].text
    assert "failed inside Sir Jee" in result.content[0].text


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "equation,expected",
    [
        ("CH4 + O2 -> CO2 + H2O", "CH₄ + 2O₂ → CO₂ + 2H₂O"),
        ("hydrogen + oxygen -> water", "2H₂ + O₂ → 2H₂O"),
        ("Fe3+ + e- -> Fe2+", None),
    ],
)
async def test_balance_equation_supports_formulas_words_and_ions(equation, expected):
    async with Client(mcp_server.server) as client:
        result = await client.call_tool("balance_equation", {"equation": equation})
    assert not result.is_error
    assert result.structured_content["tool"] == "balance"
    assert "board" not in result.structured_content
    assert "trace" not in result.structured_content
    assert result.structured_content["note"] == result.content[0].text.splitlines()[1]
    if expected is not None:
        assert expected in result.content[0].text


@pytest.mark.asyncio
@pytest.mark.parametrize("equation,message", [("asdf", "exactly one arrow"), ("", "is missing")])
async def test_balance_equation_reports_invalid_input(equation, message):
    async with Client(mcp_server.server) as client:
        result = await client.call_tool("balance_equation", {"equation": equation})
    assert result.is_error
    assert message in result.content[0].text


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "formula,expected",
    [("C6H12O6", "180 g/mol"), ("H2O", "18 g/mol"),
     ("Ca(OH)2", "74 g/mol"), ("NaCl", "58.5 g/mol")],
)
async def test_molar_mass_returns_the_computed_mass(formula, expected):
    async with Client(mcp_server.server) as client:
        result = await client.call_tool("molar_mass", {"formula": formula})
    assert not result.is_error
    assert result.structured_content["tool"] == "molar_mass"
    assert "board" not in result.structured_content
    assert "trace" not in result.structured_content
    assert result.structured_content["note"] == result.content[0].text.splitlines()[1]
    assert expected in result.content[0].text


@pytest.mark.asyncio
async def test_molar_mass_reports_an_unreadable_formula():
    async with Client(mcp_server.server) as client:
        result = await client.call_tool("molar_mass", {"formula": "xyz"})
    assert result.is_error
    assert "is not one chemical formula" in result.content[0].text


@pytest.mark.asyncio
async def test_list_trace_tools_includes_ordered_arguments_and_examples():
    async with Client(mcp_server.server) as client:
        result = await client.call_tool("list_trace_tools", {})
    assert not result.is_error
    tools = result.structured_content["tools"]
    assert [tool["name"] for tool in tools] == [tool.name for tool in trace_tools.TOOLS]
    for listed, tool in zip(tools, trace_tools.TOOLS):
        assert listed == {
            "name": tool.name, "does": tool.does, "args": tool.args,
            "example_question": tool.example[0], "example_args": tool.example[1],
        }
        assert tool.name in result.content[0].text
        assert tool.does in result.content[0].text
        assert tool.args in result.content[0].text
        assert tool.example[0] in result.content[0].text


@pytest.mark.asyncio
async def test_real_stdio_subprocess_lists_tools_and_runs_bubble_sort():
    repo_root = str(Path(__file__).resolve().parents[2])
    parameters = StdioServerParameters(
        command=sys.executable,
        args=["-m", "backend.mcp_server"],
        cwd=repo_root,
        env={**os.environ, "PYTHONPATH": repo_root},
    )
    with anyio.fail_after(60):
        async with Client(parameters) as client:
            assert len((await client.list_tools()).tools) == 12
            result = await client.call_tool(
                "trace_algorithm", {"name": "sort", "args": BUBBLE_ARGS}
            )
            assert not result.is_error
            assert "5 > 2, so they swap." in result.content[0].text


@pytest.mark.asyncio
async def test_launcher_script_works_from_any_cwd_without_pythonpath(tmp_path):
    # Desktop clients start the server with no cwd of their own and no
    # PYTHONPATH; scripts/sir_jee_mcp.py must find the backend package itself.
    repo_root = Path(__file__).resolve().parents[2]
    env = {k: v for k, v in os.environ.items() if k != "PYTHONPATH"}
    parameters = StdioServerParameters(
        command=sys.executable,
        args=[str(repo_root / "scripts" / "sir_jee_mcp.py")],
        cwd=str(tmp_path),
        env=env,
    )
    with anyio.fail_after(60):
        async with Client(parameters) as client:
            result = await client.call_tool("molar_mass", {"formula": "H2O"})
            assert not result.is_error
            assert "18 g/mol" in result.content[0].text


@pytest.mark.asyncio
async def test_timed_out_workers_keep_slots_until_they_finish(monkeypatch):
    slots = threading.BoundedSemaphore(mcp_server.MAX_LIVE_TRACES)
    monkeypatch.setattr(mcp_server, "_TRACE_SLOTS", slots)
    monkeypatch.setattr(mcp_server, "TRACE_TIMEOUT_SECONDS", 0.1)
    counter_lock = threading.Lock()
    active = peak = started = 0

    def slow_call(name, args):
        nonlocal active, peak, started
        with counter_lock:
            active += 1
            started += 1
            peak = max(peak, active)
        try:
            time.sleep(1.0)
            return {}
        finally:
            with counter_lock:
                active -= 1

    with anyio.fail_after(3.5):
        async with Client(mcp_server.server) as client:
            with monkeypatch.context() as patch:
                patch.setattr(mcp_server.trace_tools, "call", slow_call)
                results = await asyncio.gather(*[
                    client.call_tool("trace_algorithm", {"name": "sort", "args": BUBBLE_ARGS})
                    for _ in range(6)
                ])
                # A later wave must not start new workers while the first ones
                # are still running after their waiters have timed out.
                results.extend(await asyncio.gather(*[
                    client.call_tool("trace_algorithm", {"name": "sort", "args": BUBBLE_ARGS})
                    for _ in range(2)
                ]))
                for result in results:
                    assert result.is_error
                    assert any(message in result.content[0].text for message in (
                        "busy finishing other runs", "took longer than",
                    ))
                assert any("busy finishing other runs" in result.content[0].text for result in results)
                with counter_lock:
                    assert 1 <= peak <= 4
                    assert started <= 4
                await anyio.sleep(1.5)
                with counter_lock:
                    assert active == 0
            result = await client.call_tool(
                "trace_algorithm", {"name": "sort", "args": BUBBLE_ARGS}
            )
            assert not result.is_error
            assert "5 > 2, so they swap." in result.content[0].text


def _assert_all_trace_slots_available(slots):
    acquired = 0
    try:
        for _ in range(mcp_server.MAX_LIVE_TRACES):
            if not slots.acquire(blocking=False):
                break
            acquired += 1
        assert acquired == mcp_server.MAX_LIVE_TRACES
        assert not slots.acquire(blocking=False)
    finally:
        for _ in range(acquired):
            slots.release()


@pytest.mark.asyncio
async def test_expected_and_unexpected_worker_errors_do_not_leak_slots(monkeypatch):
    slots = threading.BoundedSemaphore(mcp_server.MAX_LIVE_TRACES)
    monkeypatch.setattr(mcp_server, "_TRACE_SLOTS", slots)
    async with Client(mcp_server.server) as client:
        for error_type in (trace_tools.ToolError, RuntimeError):
            def broken_call(name, args):
                raise error_type("broken run")

            monkeypatch.setattr(mcp_server.trace_tools, "call", broken_call)
            for _ in range(10):
                result = await client.call_tool(
                    "trace_algorithm", {"name": "sort", "args": BUBBLE_ARGS}
                )
                assert result.is_error
            _assert_all_trace_slots_available(slots)


@pytest.mark.asyncio
@pytest.mark.parametrize("failure", ["startup", "cancelled_before_start"])
async def test_dispatch_failure_releases_slot_and_prevents_late_work(monkeypatch, failure):
    slots = threading.BoundedSemaphore(mcp_server.MAX_LIVE_TRACES)
    monkeypatch.setattr(mcp_server, "_TRACE_SLOTS", slots)
    monkeypatch.setattr(mcp_server, "TRACE_TIMEOUT_SECONDS", 0.05)
    dispatched = []
    calls = []

    async def cannot_start(worker, *, abandon_on_cancel):
        dispatched.append(worker)
        if failure == "startup":
            raise RuntimeError("cannot start worker")
        await anyio.sleep_forever()

    def record_call(name, args):
        calls.append((name, args))
        return {}

    monkeypatch.setattr(anyio.to_thread, "run_sync", cannot_start)
    monkeypatch.setattr(mcp_server.trace_tools, "call", record_call)
    with anyio.fail_after(1):
        with pytest.raises(ToolError):
            await mcp_server._run("sort", BUBBLE_ARGS)
    _assert_all_trace_slots_available(slots)
    # A dispatched worker that arrives after cancellation must not compute
    # without a slot or release the already-returned slot a second time.
    dispatched[0]()
    assert calls == []
    _assert_all_trace_slots_available(slots)


@pytest.mark.asyncio
async def test_full_server_exposes_phase3_resources_prompts_and_one_catalog():
    # The real server object, not a fresh one: proves the Phase 3 modules are
    # wired in, and that list_trace_tools and tools://catalog cannot drift.
    import json

    async with Client(mcp_server.server) as client:
        uris = {str(r.uri) for r in (await client.list_resources()).resources}
        assert {"skill://index", "tools://catalog"} <= uris
        templates = {t.uri_template for t in (await client.list_resource_templates()).resource_templates}
        assert {"skill://{name}", "lesson://{session_id}", "lesson://{session_id}/full"} <= templates
        prompts = {p.name for p in (await client.list_prompts()).prompts}
        assert {"explain_like_age", "dry_run"} <= prompts

        listed = (await client.call_tool("list_trace_tools", {})).structured_content["tools"]
        catalog = json.loads((await client.read_resource("tools://catalog")).contents[0].text)["tools"]
        assert listed == catalog

        card = (await client.read_resource("skill://array")).contents[0].text
        assert card.startswith("# Skill card: array")
        prompt = await client.get_prompt("explain_like_age", {"topic": "bubble sort", "age": "12"})
        assert "10-18" in prompt.messages[0].content.text
