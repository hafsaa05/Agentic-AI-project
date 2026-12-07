"""Shared google-genai Client factory — one long-lived Client per API key.

Reused by every Gemini caller (lesson generation, TTS) for two reasons:

1. Forcing the httpx transport via ``httpx_async_client`` avoids the
   google-genai + aiohttp bug "AssertionError: self._connector is not None"
   that crashes every async call on this version combo.
2. Reusing the Client reuses its httpx connection pool, instead of leaking a
   fresh, never-closed session on every single LLM call.
"""

import httpx
from google.genai import Client, types

# Gemini calls can run for a long time (rich lessons), so allow a generous
# deadline. HttpOptions.timeout is in MILLISECONDS; httpx.Timeout is in SECONDS.
GEMINI_TIMEOUT_MS = 600_000  # 10 minutes

_client_cache: dict[str, Client] = {}


def make_client(api_key: str | None) -> Client:
    """Build a Client bound to `api_key` (None uses the environment default)."""
    return Client(
        api_key=api_key,
        http_options=types.HttpOptions(
            timeout=GEMINI_TIMEOUT_MS,
            httpx_async_client=httpx.AsyncClient(
                timeout=httpx.Timeout(GEMINI_TIMEOUT_MS / 1000.0),
            ),
        ),
    )


def get_client(api_key: str | None) -> Client:
    """Return the cached Client for `api_key`, creating it on first use."""
    key = api_key or ""
    client = _client_cache.get(key)
    if client is None:
        client = make_client(api_key)
        _client_cache[key] = client
    return client
