"""MongoDB async connection via motor."""

import motor.motor_asyncio

from backend.config import MONGODB_DB_NAME, MONGODB_URI

_client = motor.motor_asyncio.AsyncIOMotorClient(MONGODB_URI)
_db = _client[MONGODB_DB_NAME]
users = _db["users"]
chat_history = _db["chat_history"]
usage_events = _db["usage_events"]
replay_sessions = _db["replay_sessions"]
replay_chunks = _db["replay_chunks"]
# Generated lessons and web-research summaries, reused across requests so an
# identical ask costs no tokens. See backend/lesson_cache.py.
lesson_cache = _db["lesson_cache"]
research_cache = _db["research_cache"]
# Synthesized narration audio, content-addressed. See backend/narration_store.py.
narration_audio = _db["narration_audio"]
# Glyphs synthesised on demand, plus the misses that asked for them.
# See backend/glyph_store.py.
glyph_library = _db["glyph_library"]
# Everything MCP clients submit (stored, kept, rejected, anonymous), for the
# admin panel. See backend/mcp_submissions.py.
mcp_submissions = _db["mcp_submissions"]
# Personal MCP tokens users create on the Connect page. See backend/mcp_tokens.py.
mcp_tokens = _db["mcp_tokens"]
a2a_tasks = _db["a2a_tasks"]
