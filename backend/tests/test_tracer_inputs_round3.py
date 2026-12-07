"""Tracer inputs a QA pass found answered wrongly or refused with the wrong reason.

Each case was seen live over MCP: a value read as only its leading number, sin
taken in radians, a valid multiplication refused "keep it to 4 by 3 digits", a
repeated edge whose second weight was silently ignored.
"""

from __future__ import annotations

import pytest

from backend import trace_tools as tt


def answer(name: str, args: dict) -> str:
    return tt.call(name, args)["steps"][-1]["say"]


def refusal(name: str, args: dict) -> str:
    with pytest.raises(tt.ToolError) as exc:
        tt.call(name, args)
    return str(exc.value)


@pytest.mark.parametrize("values,expression,expected", [
    ({"a": "1/2", "b": "8"}, "a*b", "x = 4."),
    ({"a": "1,000", "b": "2"}, "a*b", "x = 2000."),
    ({"t": "30 deg"}, "sin(t)", "x = 0.5."),
    ({"t": "90°"}, "sin(t)", "x = 1."),
    ({"t": "3.14159265 rad"}, "cos(t)", "x = −1."),
    ({"v": "3 m/s", "t": "2 s"}, "v*t", "x = 6."),
])
def test_formula_reads_each_value_whole(values: dict, expression: str, expected: str) -> None:
    assert answer("formula", {"result": "x", "expression": expression, "values": values}).endswith(expected)


@pytest.mark.parametrize("values,expression", [
    ({"a": "1 000", "b": "2"}, "a*b"),
    ({"a": "-8", "b": "1/3"}, "a^b"),
])
def test_formula_refuses_what_it_cannot_read(values: dict, expression: str) -> None:
    refusal("formula", {"result": "x", "expression": expression, "values": values})


def test_trig_says_which_angle_unit_it_used() -> None:
    run = tt.call("formula", {"result": "x", "expression": "sin(t)", "values": {"t": "30"}})
    assert "Angles are in degrees." in run["steps"][0]["say"]


@pytest.mark.parametrize("name,args,reason", [
    ("fraction", {"operation": "simplify", "a": "-6/8"}, "-6/8 = -3/4"),
    ("fraction", {"operation": "simplify", "a": "0/5"}, "is 0"),
    ("written", {"operation": "multiply", "a": 999, "b": 1}, "multiplying by 1"),
    ("written", {"operation": "multiply", "a": 3, "b": 4}, "times-table fact"),
    ("written", {"operation": "divide", "a": 6, "b": 7}, "0 remainder 6"),
    ("written", {"operation": "divide", "a": 999, "b": 1}, "dividing by 1"),
    ("written", {"operation": "divide", "a": 99999, "b": 7}, "bring-down"),
    ("written", {"operation": "add", "a": 12, "b": 1, "base": 2}, "binary digits"),
    ("number", {"operation": "prime_factors", "numbers": [256]}, "8 prime factors"),
    ("number", {"operation": "prime_factors", "numbers": [97]}, "97 is prime"),
    ("equation", {"equation": "x = 5"}, "already solved"),
    ("equation", {"equation": "3(x - 2) = 9"}, "expand the brackets"),
    ("equation", {"equation": "x/2 = 4"}, "whole-number coefficients"),
    ("equation", {"equation": "x + 3 = x + 5"}, "no solution"),
    ("equation", {"equation": "2x + 1 = 2x + 1"}, "every value"),
    ("sort", {"algorithm": "bubble", "values": [3, True, 1]}, "whole numbers"),
    ("sort", {"algorithm": "bubble", "values": "1.5, 2, 3"}, "whole numbers"),
    ("weighted_graph", {"algorithm": "prim", "edges": "A-B 3, A-B 1", "start": "A"}, "given twice"),
    ("weighted_graph", {"algorithm": "dijkstra", "edges": "A-B 3, B-A 1, A-C 1", "start": "A"}, "given twice"),
    ("tree", {"operation": "bst_insert", "values": [5, 3, 8, 3]}, "3 is given twice"),
    ("dp_table", {"problem": "knapsack", "items": [[0, 8], [2, 3]], "capacity": 4}, "weights must be 1"),
    ("dp_table", {"problem": "coin_change", "coins": [1, 0, 5], "amount": 7}, "different values"),
    ("dp_table", {"problem": "coin_change", "coins": [1, 5, 5], "amount": 7}, "different values"),
])
def test_refusals_name_the_real_reason(name: str, args: dict, reason: str) -> None:
    assert reason in refusal(name, args)


@pytest.mark.parametrize("name,args,expected", [
    ("written", {"operation": "multiply", "a": 999, "b": 9}, "8991"),
    ("written", {"operation": "divide", "a": 9999, "b": 7}, "1428 remainder 3"),
    ("written", {"operation": "add", "a": 1011, "b": 11, "base": 2}, "1110"),
    ("number", {"operation": "prime_factors", "numbers": [360]}, "2³ × 3² × 5"),
    ("weighted_graph", {"algorithm": "dijkstra", "edges": "A-B 3, B-A 1", "start": "A", "directed": True}, "B 3"),
    ("tree", {"operation": "build_max_heap", "values": [5, 3, 8, 3]}, "8, 3, 5, 3"),
    ("fraction", {"operation": "simplify", "a": "6/8"}, "3/4"),
])
def test_valid_inputs_still_run(name: str, args: dict, expected: str) -> None:
    assert expected in answer(name, args)


def test_stack_and_queue_take_four_values_or_none() -> None:
    # Seen live: queue [4] ran "enqueue 4, 7, 10, 13", values nobody gave.
    assert "at least 4" in refusal("stack_queue", {"structure": "queue", "values": [4]})
    assert tt.call("stack_queue", {"structure": "stack", "values": [1, 2, 3, 4]})
    assert tt.call("stack_queue", {"structure": "stack"})


def test_skill_card_accepts_the_uri_its_index_lists() -> None:
    from mcp.server.mcpserver import MCPServer

    from backend import mcp_resources

    server = MCPServer("t")
    mcp_resources.register(server)
    tool = server._tool_manager.get_tool("get_skill_card")
    assert tool.fn("skill://array") == tool.fn("array")


@pytest.mark.parametrize("angle", ["90 deg", "270°"])
def test_tan_of_a_right_angle_is_undefined(angle: str) -> None:
    assert "undefined" in refusal("formula", {"result": "x", "expression": "tan(t)", "values": {"t": angle}})


def test_gcd_keeps_the_order_asked_and_takes_zero() -> None:
    assert tt.call("recursion", {"function": "gcd", "numbers": [12, 18]})["steps"][0]["say"].startswith("Call g(12,18)")
    assert "g(100,0) = 100" in answer("recursion", {"function": "gcd", "numbers": [100, 0]})
