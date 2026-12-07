"""Admin authorization shared by admin endpoints (stats, session replays)."""

import hmac

from fastapi import HTTPException, Request

from backend.auth import decode_token
from backend.config import ADMIN_EMAILS, ADMIN_PASSWORD


def require_admin(request: Request) -> str:
    """Authorize an admin request: the ADMIN_PASSWORD from the environment, or a
    signed-in user whose email is in ADMIN_EMAILS. An unset password disables
    the password path entirely."""
    auth_header = request.headers.get("Authorization", "")
    if not auth_header.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Authentication required")
    token = auth_header[7:]
    if ADMIN_PASSWORD and hmac.compare_digest(token.encode(), ADMIN_PASSWORD.encode()):
        return "admin"
    try:
        payload = decode_token(token)
    except Exception:
        raise HTTPException(status_code=401, detail="Invalid token")
    email = (payload.get("email") or "").lower()
    if not ADMIN_EMAILS or email not in ADMIN_EMAILS:
        raise HTTPException(status_code=403, detail="Admin access required")
    return email
