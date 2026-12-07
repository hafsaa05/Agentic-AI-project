"""Keep logging separate from the MCP stdio wire.

The MCP 2.x stdio transport duplicates fd 1 into a private descriptor for JSON-RPC.
It then duplicates fd 2 onto fd 1 when MCPServer.run('stdio') starts.
Later print(), sys.stdout.write(), and children inheriting fd 1 write to stderr.
This diversion only works if sys.stdout is still backed by fd 1 at startup.
Configure logging here and never replace sys.stdout before starting the server.
"""

from __future__ import annotations

import logging
import os
import sys


def configure_stdio_logging(level: str = "INFO") -> None:
    """Reset root handlers to stderr, honoring MCP_LOG_LEVEL when present."""
    requested = os.environ.get("MCP_LOG_LEVEL", level).upper()
    # logging.getLevelNamesMapping() is 3.11+; the Docker image runs 3.10.
    known = {"CRITICAL", "ERROR", "WARNING", "INFO", "DEBUG"}
    resolved = getattr(logging, requested) if requested in known else logging.INFO
    # Force removes existing root handlers, including any attached to stdout.
    logging.basicConfig(
        stream=sys.stderr,
        level=resolved,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
        force=True,
    )


def assert_stdout_untouched() -> None:
    """Call right before server.run('stdio') to check stdout still uses fd 1."""
    message = (
        "sys.stdout must remain backed by fd 1 before server.run('stdio'); "
        "do not replace sys.stdout."
    )
    try:
        untouched = sys.stdout is not None and sys.stdout.fileno() == 1
    except (OSError, ValueError, AttributeError) as exc:
        raise RuntimeError(message) from exc
    if not untouched:
        raise RuntimeError(message)
