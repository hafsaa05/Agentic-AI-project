"""A deliberately noisy MCP server used only by the stdio hygiene test."""

from __future__ import annotations

import logging
import subprocess
import sys

from mcp.server.mcpserver import MCPServer

from backend.mcp_stdio import assert_stdout_untouched, configure_stdio_logging

server = MCPServer("stdio-hygiene-test")


@server.tool()
def noisy() -> str:
    """Produce noise through Python, logging, and an inherited child fd."""
    print("NOISE-PRINT")
    sys.stdout.write("NOISE-WRITE\n")
    sys.stdout.flush()
    logging.getLogger("noisy").warning("NOISE-LOG")
    subprocess.run([sys.executable, "-c", 'print("NOISE-CHILD")'], check=True)
    return "clean"


if __name__ == "__main__":
    configure_stdio_logging()
    assert_stdout_untouched()
    server.run("stdio")
