"""Vercel entrypoint — the whole FastAPI app as one Python function.

vercel.json rewrites every path here, and FastAPI does its own routing, so the
URLs are identical to the container deploy (/api/health, /api/generate-lesson,
...). deploy.sh copies backend/ next to this directory before deploying.
"""

from backend.main import app  # noqa: F401 - Vercel looks for `app`
