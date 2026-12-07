"""Sign in with Google.

The browser shows Google's own button (Google Identity Services). When the
learner picks an account, Google hands the page a signed ID token; the page
posts it here. We check the token's signature, issuer, audience (our client
id) and expiry with google-auth, require a verified email, then find the
Sir Jee account with that email or make one, and answer exactly like the
email login does: our own JWT plus name and email.

An account first made with a password can also sign in with Google (Google
has verified the address, so it is the same person); it keeps its password.
An account made with Google has no password, and the password login tells
its owner to use the Google button instead of "wrong password".
"""

from __future__ import annotations

import asyncio
import logging
import os
from typing import Any

from fastapi import HTTPException

logger = logging.getLogger(__name__)

GOOGLE_ISSUERS = {"accounts.google.com", "https://accounts.google.com"}


def client_ids() -> list[str]:
    """OAuth Web client ids this server accepts tokens for (comma-separated)."""
    raw = os.getenv("GOOGLE_OAUTH_CLIENT_ID", "")
    return [c.strip() for c in raw.split(",") if c.strip()]


def public_client_id() -> str:
    """The id the sign-in page should use; empty means Google sign-in is off."""
    ids = client_ids()
    return ids[0] if ids else ""


def _verify_with_google(credential: str) -> dict[str, Any]:
    """Check the ID token's signature, expiry and audience. Blocking (fetches Google's keys)."""
    from google.auth.transport import requests as google_requests
    from google.oauth2 import id_token

    ids = client_ids()
    claims = id_token.verify_oauth2_token(credential, google_requests.Request(), audience=None)
    if claims.get("aud") not in ids:
        raise ValueError("token was issued for another app")
    return dict(claims)


def identity_from_claims(claims: dict[str, Any]) -> dict[str, str]:
    """The fields we keep, after the checks google-auth leaves to the caller."""
    if claims.get("iss") not in GOOGLE_ISSUERS:
        raise ValueError("token not issued by Google")
    email = str(claims.get("email") or "").strip().lower()
    if not email:
        raise ValueError("token has no email")
    if claims.get("email_verified") not in (True, "true"):
        raise ValueError("Google has not verified this email")
    name = str(claims.get("name") or claims.get("given_name") or email.split("@")[0]).strip()[:50]
    return {"email": email, "name": name or email.split("@")[0], "sub": str(claims.get("sub") or "")}


async def verify_credential(credential: str) -> dict[str, str]:
    if not client_ids():
        raise HTTPException(status_code=503, detail="Google sign-in is not set up on this server.")
    if not credential or len(credential) > 4096:
        raise HTTPException(status_code=400, detail="Missing Google sign-in token.")
    try:
        claims = await asyncio.to_thread(_verify_with_google, credential)
        return identity_from_claims(claims)
    except HTTPException:
        raise
    except Exception as e:  # noqa: BLE001 - any failure means "not signed in"
        logger.info("Google sign-in rejected: %s", e)
        raise HTTPException(status_code=401, detail="Google sign-in failed. Please try again.") from e


async def find_or_create_user(users_col: Any, who: dict[str, str]) -> dict[str, Any]:
    """The account for this Google identity: existing by email, else a new one."""
    user = await users_col.find_one({"email": who["email"]})
    if user:
        if who["sub"] and not user.get("google_sub"):
            await users_col.update_one({"_id": user["_id"]}, {"$set": {"google_sub": who["sub"]}})
        return user
    doc = {"name": who["name"], "email": who["email"], "password": None, "google_sub": who["sub"]}
    try:
        result = await users_col.insert_one(doc)
    except Exception:  # two first sign-ins at once: the unique email index lets one win
        user = await users_col.find_one({"email": who["email"]})
        if user:
            return user
        raise
    return {**doc, "_id": result.inserted_id}
