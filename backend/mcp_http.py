"""Build the stateless MCP HTTP transport with bearer and host checks."""

from __future__ import annotations

import os

from mcp.server.mcpserver import MCPServer
from mcp.server.transport_security import TransportSecuritySettings
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Receive, Scope, Send

from backend import mcp_tokens
from backend.mcp_access import token_user


def allowed_hosts() -> list[str]:
    return [host.strip() for host in os.environ.get(
        "MCP_ALLOWED_HOSTS", "127.0.0.1:*,localhost:*,[::1]:*",
    ).split(",") if host.strip()]


def allowed_origins() -> list[str]:
    return [origin.strip() for origin in os.environ.get(
        "MCP_ALLOWED_ORIGINS", "http://127.0.0.1:*,http://localhost:*",
    ).split(",") if origin.strip()]


class BearerAuthMiddleware:
    """Let anonymous requests through and reject invalid supplied credentials."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        if os.environ.get("MCP_HTTP_ENABLED", "true").strip().lower() != "true":
            await JSONResponse({"error": "not found"}, status_code=404)(scope, receive, send)
            return
        # Only this middleware may say which account a user token belongs to.
        headers = [(k, v) for k, v in scope.get("headers", []) if k.lower() != mcp_tokens.USER_HEADER]
        credentials = [value.decode("latin-1") for key, value in headers if key.lower() == b"authorization"]
        if credentials:
            user = None
            if len(credentials) == 1 and token_user(credentials[0]) is None:
                parts = credentials[0].split()
                bearer = parts[1] if len(parts) == 2 and parts[0].lower() == "bearer" else ""
                user = await mcp_tokens.verify(bearer)
                if user is not None:
                    headers.append((mcp_tokens.USER_HEADER, user.encode("latin-1")))
            elif len(credentials) == 1:
                user = "env"
            if user is None:
                await JSONResponse(
                    {"error": "invalid token"}, status_code=401,
                    headers={"WWW-Authenticate": "Bearer"},
                )(scope, receive, send)
                return
        await self.app({**scope, "headers": headers}, receive, send)


def build_mcp_http_app(server: MCPServer) -> ASGIApp:
    """Build before entering this server's single session-manager lifespan."""
    app = server.streamable_http_app(
        streamable_http_path="/", stateless_http=True, json_response=True,
        transport_security=TransportSecuritySettings(
            enable_dns_rebinding_protection=True,
            allowed_hosts=allowed_hosts(), allowed_origins=allowed_origins(),
        ),
    )
    return BearerAuthMiddleware(app)


class ExactMountPath:
    """Serve the bare mount path ("/mcp") with the mounted app.

    Starlette's Mount("/mcp") only matches "/mcp/...". Without a route for the
    bare path, "/mcp" falls through to the SPA's root StaticFiles mount and
    every client configured with ".../mcp" gets 405. Register this as a Route
    for the bare path; it forwards to the mounted app as if "/mcp/" was asked.
    """

    def __init__(self, app: ASGIApp, mount_path: str) -> None:
        self.app = app
        self.mount_path = mount_path.rstrip("/")

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        inner = dict(scope)
        inner["path"] = "/"
        inner["raw_path"] = b"/"
        inner["root_path"] = scope.get("root_path", "") + self.mount_path
        await self.app(inner, receive, send)
