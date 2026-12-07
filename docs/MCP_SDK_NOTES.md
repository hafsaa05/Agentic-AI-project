# MCP SDK notes (Phase 1.2 spike results)

Installed: `mcp==2.3.0` (+ `mcp-types`, `pyjwt`, `sse-starlette`, `pywin32` on Windows only).
Python 3.14.3. Installing it changed no existing package version. Backend suite unchanged: 1055 passed.

Every item below was exercised by a throwaway spike (in-memory client, FastAPI-mounted
streamable HTTP under uvicorn, and a stdio subprocess): 17/17 checks passed.

## API differences from the plan (which was written against 1.x names)

| Plan said | mcp 2.3 reality |
|---|---|
| `from mcp.server.fastmcp import FastMCP` | **Removed.** `from mcp.server.mcpserver import MCPServer`. Same decorator style. |
| `mcp.shared.memory.create_connected_server_and_client_session` | `from mcp.client import Client`; `async with Client(server) as c:` connects in memory. The same `Client` takes a URL (`"http://host/mcp"`) or `StdioServerParameters`. |
| camelCase fields (`isError`, `structuredContent`, `inputSchema`) | Python attributes are **snake_case**: `is_error`, `structured_content`, `input_schema`, `read_only_hint`, `uri_template`, `mime_type`, `resource_templates`. Constructors still accept the camelCase aliases (`types.CallToolResult(content=..., structuredContent=...)`). Wire format is camelCase as per spec. |
| `ToolError` from fastmcp | `from mcp.server.mcpserver.exceptions import ToolError, ResourceNotFoundError` |

## Confirmed behaviour

- **Tools**: `@server.tool(annotations=types.ToolAnnotations(readOnlyHint=True, ...))`. A `Literal[...]` parameter becomes a JSON-schema `enum` the client sees.
- **Text + structured result**: return `types.CallToolResult(content=[types.TextContent(text=...)], structuredContent={...})`; the client gets both.
- **Errors**: `raise ToolError("msg")` -> `is_error=True`, text `"Error executing tool <name>: msg"`. A bad enum value -> `is_error=True` with the pydantic validation text. **Any other exception is hidden**: text is only `"Error executing tool <name>"` (no message, no secrets leaked). So every message the model must see has to be raised as `ToolError`.
- **Resources**: `@server.resource("skill://{name}", mime_type="text/markdown")` is listed as a template; static `@server.resource("tools://catalog")` listed as a resource. `ResourceNotFoundError` reaches the client as `MCPError` (raised by `read_resource`).
- **Prompts**: `@server.prompt()` on a function returning `str` -> one user message; arguments come from the signature.
- **Streamable HTTP inside FastAPI**:
  ```python
  mcp_app = server.streamable_http_app(streamable_http_path="/", stateless_http=True, json_response=True)
  # in FastAPI lifespan:
  async with server.session_manager.run():
      yield
  app.mount("/mcp", mcp_app)
  ```
  `streamable_http_app()` must be called **before** touching `server.session_manager` (it raises otherwise). Both `/mcp` and `/mcp/` work for clients. `/api/health` unaffected.
- **Host guard (DNS-rebinding)**: on by default; `host="127.0.0.1"` default means a foreign `Host:` header gets **421 Misdirected Request**. For Render/Cloud Run the deploy must pass `transport_security=TransportSecuritySettings(allowed_hosts=[...], allowed_origins=[...])` (or the public host), otherwise every remote call is 421. Phase 5.2 task.
- **stdio**: `server.run("stdio")` in a subprocess works with `Client(StdioServerParameters(command=python, args=[...]))`.
- Server logs (`Invalid Host header`, session manager start/stop) go to **stderr**, not stdout.

## Not yet checked (do in the phase that needs it)

- Progress notifications from a tool (`Context.report_progress`) -> Phase 4.1.
- `token_verifier` / auth settings vs. our own bearer middleware -> Phase 5.3.
