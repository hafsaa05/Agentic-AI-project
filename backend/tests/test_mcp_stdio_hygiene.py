"""Keep ordinary output off the MCP stdio wire."""

from __future__ import annotations

import io
import json
import logging
import os
from pathlib import Path
import queue
import subprocess
import sys
import threading
import time
from typing import Any, BinaryIO

import pytest
from mcp import types as mcp_types


@pytest.mark.parametrize(
    ("level", "env_level", "expected"),
    [
        (None, None, logging.INFO),
        ("DEBUG", None, logging.DEBUG),
        ("ERROR", "WARNING", logging.WARNING),
        ("DEBUG", "invalid", logging.INFO),
        ("invalid", None, logging.INFO),
    ],
)
def test_unit_logging_goes_to_stderr(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    level: str | None,
    env_level: str | None,
    expected: int,
) -> None:
    from backend.mcp_stdio import configure_stdio_logging

    if env_level is None:
        monkeypatch.delenv("MCP_LOG_LEVEL", raising=False)
    else:
        monkeypatch.setenv("MCP_LOG_LEVEL", env_level)
    root = logging.getLogger()
    saved_handlers, saved_level = root.handlers[:], root.level
    # Detach (not close) the real handlers first: basicConfig(force=True) closes
    # whatever is on root, and restoring closed handlers would mute later tests.
    for handler in saved_handlers:
        root.removeHandler(handler)
    root.addHandler(logging.StreamHandler(sys.stdout))
    try:
        if level is None:
            configure_stdio_logging()
        else:
            configure_stdio_logging(level)
        assert root.handlers
        assert all(handler.stream is sys.stderr for handler in root.handlers)
        assert root.level == expected
        root.warning("logging probe")
        captured = capsys.readouterr()
        assert "logging probe" in captured.err
        assert "logging probe" not in captured.out
    finally:
        for handler in root.handlers[:]:
            root.removeHandler(handler)
            handler.close()
        root.handlers[:] = saved_handlers
        root.setLevel(saved_level)


def test_unit_assert_stdout_untouched_raises_when_replaced(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from backend.mcp_stdio import assert_stdout_untouched

    monkeypatch.setattr(sys, "stdout", io.StringIO())
    with pytest.raises(RuntimeError, match="stdout"):
        assert_stdout_untouched()


def test_wire_is_pure_jsonrpc() -> None:
    repo_root = Path(__file__).resolve().parents[2]
    env = os.environ.copy()
    env.update(
        PYTHONPATH=str(repo_root), PYTHONUNBUFFERED="1", MCP_LOG_LEVEL="INFO"
    )
    process = subprocess.Popen(
        [sys.executable, "-m", "backend.tests.mcp_noisy_server"],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        cwd=repo_root,
        env=env,
    )
    assert process.stdin is not None
    assert process.stdout is not None
    assert process.stderr is not None
    stdout_lines: list[bytes] = []
    stderr_lines: list[bytes] = []
    lines: queue.Queue[bytes | None] = queue.Queue()

    def read_pipe(
        stream: BinaryIO,
        output: list[bytes],
        events: queue.Queue[bytes | None] | None = None,
    ) -> None:
        try:
            for line in iter(stream.readline, b""):
                output.append(line)
                if events is not None:
                    events.put(line)
        finally:
            if events is not None:
                events.put(None)

    readers = [
        threading.Thread(
            target=read_pipe, args=(process.stdout, stdout_lines, lines), daemon=True
        ),
        threading.Thread(
            target=read_pipe, args=(process.stderr, stderr_lines), daemon=True
        ),
    ]
    for reader in readers:
        reader.start()

    # One deadline covers initialization and the tool call, without pipe polling.
    deadline = time.monotonic() + 30

    def send(message: dict[str, Any]) -> None:
        process.stdin.write((json.dumps(message) + "\n").encode("utf-8"))
        process.stdin.flush()

    def receive(response_id: int) -> dict[str, Any]:
        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise TimeoutError("MCP response deadline exceeded (30s)")
            try:
                line = lines.get(timeout=remaining)
            except queue.Empty as exc:
                raise TimeoutError("MCP response deadline exceeded (30s)") from exc
            if line is None:
                raise RuntimeError("MCP stdout closed before the response arrived")
            if not line.strip():
                continue
            message = json.loads(line.decode("utf-8", errors="replace"))
            assert isinstance(message, dict) and message.get("jsonrpc") == "2.0"
            if message.get("id") == response_id:
                return message

    failure: Exception | None = None
    response: dict[str, Any] = {}
    try:
        send({
            "jsonrpc": "2.0", "id": 1, "method": "initialize",
            "params": {
                "protocolVersion": getattr(
                    mcp_types, "LATEST_PROTOCOL_VERSION", "2025-06-18"
                ),
                "capabilities": {},
                "clientInfo": {"name": "stdio-hygiene-test", "version": "1.0"},
            },
        })
        assert "error" not in receive(1)
        send({"jsonrpc": "2.0", "method": "notifications/initialized"})
        send({
            "jsonrpc": "2.0", "id": 2, "method": "tools/call",
            "params": {"name": "noisy", "arguments": {}},
        })
        response = receive(2)
    except Exception as exc:
        failure = exc
        process.kill()
    finally:
        try:
            process.stdin.close()
        except OSError:
            pass
        try:
            process.wait(timeout=10)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait(timeout=5)
            failure = failure or TimeoutError("MCP server did not exit within 10s")
        for reader in readers:
            reader.join(timeout=2)

    stdout = b"".join(stdout_lines).decode("utf-8", errors="replace")
    stderr = b"".join(stderr_lines).decode("utf-8", errors="replace")
    assert all(not reader.is_alive() for reader in readers), stderr
    process.stdout.close()
    process.stderr.close()
    if failure is not None:
        pytest.fail(f"{type(failure).__name__}: {failure}\nstderr:\n{stderr}")
    assert process.returncode == 0, stderr
    for line in stdout.splitlines():
        if line.strip():
            message = json.loads(line)
            assert isinstance(message, dict) and message.get("jsonrpc") == "2.0"
    assert "error" not in response, response
    result = response["result"]
    assert not result.get("isError", False), result
    assert any("clean" in item.get("text", "") for item in result["content"]), result
    for noise in ("NOISE-PRINT", "NOISE-WRITE", "NOISE-CHILD", "NOISE-LOG"):
        assert noise not in stdout, stdout
        assert noise in stderr, stderr
