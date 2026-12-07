"""Expose Sir Jee's exact dry runs over MCP.
The client model reads the learner's question and chooses a tracer and arguments.
Sir Jee computes the procedure and returns its exact steps.
The client model explains those returned steps at the learner's level.
The tracers use CPU only and need no database or network connection.
Run python -m backend.mcp_server to serve MCP over stdio.
Logging stays on stderr so stdout can carry the MCP protocol.
The FastAPI app also serves stateless HTTP at /mcp with token access and limits.
"""

from __future__ import annotations

import argparse
import json
import logging
import threading
from typing import Annotated, Literal

import anyio
from mcp import types
from mcp.server.mcpserver import Context, MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.shared.exceptions import MCPError
from pydantic import BeforeValidator, Field, ValidationError

from backend import mcp_history, mcp_lessons, mcp_prompts, mcp_resources, trace_tools
from backend.mcp_access import caller_from, check_rate
from backend.mcp_format import dry_run_payload, render_dry_run
from backend.mcp_stdio import assert_stdout_untouched, configure_stdio_logging


logger = logging.getLogger(__name__)

SERVER_VERSION = "0.1.0"
TRACE_TIMEOUT_SECONDS = 10.0
MAX_LIVE_TRACES = 4
_TRACE_SLOTS = threading.BoundedSemaphore(MAX_LIVE_TRACES)

INSTRUCTIONS = (
    "Call a Sir Jee tool for any procedure: sorting, searching, stacks/queues, "
    "linked lists, trees, graphs, shortest paths/spanning trees, recursion, "
    "dynamic programming, written arithmetic, HCF/LCM/primes/binary, fractions, "
    "equations, balancing chemical equations, moles, molar mass, plugging numbers "
    "into a formula, or explaining a concept. Never compute the steps yourself. "
    "The client model reads the question; Sir Jee computes. Then explain the "
    "returned steps in your own words at the learner's level. If a tool returns "
    "an error, fix the arguments as the message says and try once more. "
    "Use list_trace_tools to see every tool's arguments."
)

TraceName = Literal[tuple(t.name for t in trace_tools.TOOLS)]

_ANNOTATIONS = types.ToolAnnotations(
    readOnlyHint=True, idempotentHint=True, openWorldHint=False, destructiveHint=False
)


def _menu() -> str:
    return "\n".join(f"- {tool.name}: {tool.does}" for tool in trace_tools.TOOLS)


def _arg_guide() -> str:
    return "\n\n".join(
        f'{tool.name}: {tool.args}\n  e.g. "{tool.example[0]}" -> '
        f"{json.dumps(tool.example[1], ensure_ascii=False)}"
        for tool in trace_tools.TOOLS
    )


async def _run(
    tool_name: str, args: dict, include_board: bool = False
) -> types.CallToolResult:
    slots = _TRACE_SLOTS
    if not slots.acquire(blocking=False):
        raise ToolError("Sir Jee is busy finishing other runs: try again in a moment")

    state_lock = threading.Lock()
    worker_state = "pending"

    def run_trace() -> dict | None:
        nonlocal worker_state
        with state_lock:
            # Cancellation can win the race before a queued worker starts.
            if worker_state == "cancelled":
                return None
            worker_state = "running"
        try:
            return trace_tools.call(tool_name, args)
        finally:
            # Abandoning the waiter must not free a still-running worker's slot.
            slots.release()

    try:
        with anyio.fail_after(TRACE_TIMEOUT_SECONDS):
            raw = await anyio.to_thread.run_sync(
                run_trace,
                abandon_on_cancel=True,
            )
    except trace_tools.ToolError as exc:
        raise ToolError(str(exc)) from None
    except TimeoutError:
        raise ToolError(
            f"that run took longer than {TRACE_TIMEOUT_SECONDS:g} s: use a smaller example"
        ) from None
    except Exception:
        logger.exception("Sir Jee tracer %s failed", tool_name)
        raise ToolError("the run failed inside Sir Jee: try different arguments") from None
    finally:
        with state_lock:
            if worker_state == "pending":
                worker_state = "cancelled"
                slots.release()
    return types.CallToolResult(
        content=[types.TextContent(text=render_dry_run(raw, tool_name))],
        structuredContent=dry_run_payload(raw, tool_name, include_board=include_board),
    )


def _coerce_args(args) -> dict:
    if isinstance(args, dict):
        return args
    if args is None:
        return {}
    message = '"args" must be an object, like {"algorithm": "bubble", "values": [5, 2, 9]}'
    if isinstance(args, str):
        text = args.strip()
        if not text:
            return {}
        try:
            parsed = json.loads(text)
        except json.JSONDecodeError:
            raise ToolError(message) from None
        if isinstance(parsed, dict):
            return parsed
    raise ToolError(message)


def _validate_args(args) -> dict:
    """Keep coercion errors visible during the SDK's argument validation."""
    try:
        return _coerce_args(args)
    except ToolError as exc:
        # The SDK exposes Pydantic validation errors, but hides ToolError raised
        # before the tool function starts. Preserve our fix-it text there too.
        raise ValueError(str(exc)) from None


_TRACE_DESCRIPTION = (
    "Runs one of Sir Jee's tracers and returns the exact step-by-step dry run. "
    "Explain the returned steps to the learner.\n" + _menu()
)


def _register_trace_tools(server: MCPServer) -> None:
    @server.tool(
        title="Trace an algorithm or procedure",
        description=_TRACE_DESCRIPTION,
        annotations=_ANNOTATIONS,
    )
    async def trace_algorithm(
        name: Annotated[TraceName, Field(description="Which tracer to run (see the tool description).")],
        args: Annotated[
            dict,
            # MCP may pre-decode JSON strings before Pydantic validates this object.
            # Reject decoded arrays with the same fix-it message as raw strings.
            BeforeValidator(_validate_args),
            Field(description="Arguments for that tracer, as an object. Formats:\n" + _arg_guide()),
        ] = {},
        include_board: Annotated[
            bool,
            Field(description="Also return the raw board trace (layout data for drawing the run). "
                              "Leave false unless you will render it."),
        ] = False,
        *, ctx: Context,
    ) -> types.CallToolResult:
        check_rate(caller_from(ctx), "trace")
        return await _run(name, _coerce_args(args), include_board=include_board)


    @server.tool(
        description=(
            'Balance a chemical equation using formulas like "Fe + O2 -> Fe2O3". '
            'Ions like Fe3+ and e- are allowed; word equations like '
            '"hydrogen + oxygen -> water" also work.'
        ),
        annotations=_ANNOTATIONS,
    )
    async def balance_equation(equation: str, *, ctx: Context) -> types.CallToolResult:
        check_rate(caller_from(ctx), "trace")
        return await _run("balance", {"equation": equation})


    @server.tool(
        description=(
            "Compute the molar mass of one substance, atom by atom, "
            "for example C6H12O6, Ca(OH)2, CuSO4.5H2O or a common name like glucose. Uses the rounded "
            "relative atomic masses school books and exams use (H 1, C 12, O 16, Cl 35.5, Cu 63.5), so "
            "glucose is 180 g/mol, not 180.16."
        ),
        annotations=_ANNOTATIONS,
    )
    async def molar_mass(formula: str, *, ctx: Context) -> types.CallToolResult:
        check_rate(caller_from(ctx), "trace")
        return await _run("molar_mass", {"formula": formula})


    @server.tool(
        description="List every Sir Jee tracer with its arguments and an example question and call.",
        annotations=_ANNOTATIONS,
    )
    async def list_trace_tools(*, ctx: Context) -> types.CallToolResult:
        check_rate(caller_from(ctx), "trace")
        # One source for the tool catalog, shared with the tools://catalog resource.
        tools = mcp_resources.catalog()
        text = "Sir Jee tracers: arguments and examples\n" + "\n\n".join(
            f'{tool["name"]}: {tool["does"]}\n'
            f'  args: {tool["args"]}\n'
            f'  e.g. "{tool["example_question"]}" -> '
            f'{json.dumps(tool["example_args"], ensure_ascii=False)}'
            for tool in tools
        )
        return types.CallToolResult(
            content=[types.TextContent(text=text)], structuredContent={"tools": tools}
        )

def _limit_registered_tools(server: MCPServer) -> None:
    """Wrap tools owned by the resource and prompt modules at assembly time."""
    # The SDK exposes registration metadata through its tool manager.
    skill = server._tool_manager.get_tool("get_skill_card")
    explain = server._tool_manager.get_tool("explain_like_age")

    def get_skill_card(name: str, *, ctx: Context) -> str:
        check_rate(caller_from(ctx), "trace")
        return skill.fn(name)

    def explain_like_age(topic: str, age: str, level: str = "beginner", *, ctx: Context) -> str:
        check_rate(caller_from(ctx), "trace")
        return explain.fn(topic, age, level)

    for original, wrapper in ((skill, get_skill_card), (explain, explain_like_age)):
        server.remove_tool(original.name)
        server.add_tool(
            wrapper, name=original.name, title=original.title,
            description=original.description, annotations=original.annotations,
            icons=original.icons, meta=original.meta,
        )


def _explain_arguments(tool: str, error: ValidationError) -> str:
    """A wrong-argument error in plain words, without pydantic's internals and links."""
    problems = []
    for item in error.errors()[:5]:
        where = ".".join(str(p) for p in item.get("loc", ()) if p != tool + "Arguments") or "arguments"
        message = str(item.get("msg") or "is not valid")
        if item.get("type") == "missing":
            message = "is required"
        elif item.get("type") == "literal_error":
            message = message.replace("Input should be", "must be")
        else:
            message = message.replace("Input should be", "should be")
        problems.append(f'"{where}" {message}')
    return f"{tool}: " + "; ".join(problems) + ". See the tool's input schema."


def _plain_argument_errors(instance: MCPServer) -> None:
    """Report schema mismatches as plain sentences.

    The SDK passes pydantic's text through ("1 validation error for
    molar_massArguments ... https://errors.pydantic.dev/..."), which names
    internal classes and a docs site instead of the argument to fix.
    """
    original = instance.call_tool

    async def call_tool(name, arguments, context=None):  # same signature as the SDK method
        try:
            return await original(name, arguments, context)
        except ToolError as exc:
            if isinstance(exc.__cause__, ValidationError):
                raise ToolError(_explain_arguments(name, exc.__cause__)) from None
            raise

    instance.call_tool = call_tool  # type: ignore[method-assign]

    original_prompt = instance.get_prompt

    async def get_prompt(name, arguments=None, context=None):  # same signature as the SDK method
        # A missing or misspelt prompt argument surfaced as -32603 "Internal
        # server error"; it is the caller's to fix, so say which arguments exist.
        try:
            return await original_prompt(name, arguments, context)
        except MCPError:
            raise
        except ValueError as exc:
            prompt = instance._prompt_manager.get_prompt(name)
            if prompt is None:
                raise MCPError(code=types.INVALID_PARAMS, message=f"unknown prompt {name!r}") from None
            wanted = ", ".join(f"{a.name}{'' if a.required else ' (optional)'}" for a in prompt.arguments or [])
            given = ", ".join(sorted(arguments or {})) or "none"
            raise MCPError(code=types.INVALID_PARAMS,
                           message=f"prompt {name!r} takes: {wanted}; got: {given}") from exc

    instance.get_prompt = get_prompt  # type: ignore[method-assign]


def build_server() -> MCPServer:
    """Create a fully registered server with its own HTTP lifespan."""
    instance = MCPServer(
        "sir-jee", title="Sir Jee", instructions=INSTRUCTIONS, version=SERVER_VERSION,
    )
    _register_trace_tools(instance)
    mcp_resources.register(instance)
    mcp_history.register(instance)
    mcp_prompts.register(instance)
    mcp_lessons.register(instance)
    _limit_registered_tools(instance)
    _plain_argument_errors(instance)
    return instance


server = build_server()


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--transport", choices=["stdio"], default="stdio")
    parser.parse_args(argv)
    configure_stdio_logging()
    assert_stdout_untouched()
    server.run("stdio")


if __name__ == "__main__":
    main()
