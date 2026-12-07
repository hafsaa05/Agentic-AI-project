"""Start the Sir Jee MCP server over stdio from any working directory.

Desktop MCP clients (Claude Desktop, Gemini CLI, Cursor) launch a command with no
working directory of their own, so ``python -m backend.mcp_server`` cannot find
the ``backend`` package there. Point the client at this file instead:

    <repo>/.venv/Scripts/python.exe <repo>/scripts/sir_jee_mcp.py

It puts the repository root on ``sys.path`` and hands over to
``backend.mcp_server.main``. Nothing is printed: stdout carries the protocol.
"""

from __future__ import annotations

import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from backend.mcp_server import main  # noqa: E402  (needs the path above)

if __name__ == "__main__":
    main()
