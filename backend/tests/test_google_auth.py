"""Sign in with Google: token checks, account linking, and the endpoints.

Runs WITHOUT MongoDB or the network: Google's verifier and the users
collection are faked.
"""

from __future__ import annotations

import asyncio
from typing import Any

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from backend import google_auth

CLIENT = "123-abc.apps.googleusercontent.com"


def claims(**over: Any) -> dict[str, Any]:
    base = {"iss": "https://accounts.google.com", "aud": CLIENT, "sub": "g-1", "email": "Ali@Example.com",
            "email_verified": True, "name": "Ali Khan"}
    return {**base, **over}


class FakeUsers:
    def __init__(self, *docs: dict[str, Any]) -> None:
        self.docs = [dict(d) for d in docs]
        self.next_id = 100

    async def find_one(self, q: dict[str, Any]) -> dict[str, Any] | None:
        return next((d for d in self.docs if all(d.get(k) == v for k, v in q.items())), None)

    async def insert_one(self, doc: dict[str, Any]) -> Any:
        self.next_id += 1
        self.docs.append({**doc, "_id": self.next_id})
        return type("R", (), {"inserted_id": self.next_id})()

    async def update_one(self, q: dict[str, Any], upd: dict[str, Any]) -> None:
        doc = await self.find_one(q)
        assert doc is not None
        doc.update(upd["$set"])


@pytest.fixture
def configured(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GOOGLE_OAUTH_CLIENT_ID", f" {CLIENT} , other.apps.googleusercontent.com")


def test_identity_keeps_a_lowercased_verified_email_and_the_name() -> None:
    assert google_auth.identity_from_claims(claims()) == {"email": "ali@example.com", "name": "Ali Khan", "sub": "g-1"}


@pytest.mark.parametrize("bad", [
    {"iss": "https://evil.example"},
    {"email": ""},
    {"email_verified": False},
])
def test_identity_rejects_tokens_we_must_not_trust(bad: dict[str, Any]) -> None:
    with pytest.raises(ValueError):
        google_auth.identity_from_claims(claims(**bad))


def test_name_falls_back_to_the_email_when_google_has_none() -> None:
    assert google_auth.identity_from_claims(claims(name="", given_name=""))["name"] == "ali"


def test_client_ids_are_read_from_env(configured: None) -> None:
    assert google_auth.client_ids() == [CLIENT, "other.apps.googleusercontent.com"]
    assert google_auth.public_client_id() == CLIENT


def test_off_without_a_client_id(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("GOOGLE_OAUTH_CLIENT_ID", raising=False)
    with pytest.raises(HTTPException) as e:
        asyncio.run(google_auth.verify_credential("x"))
    assert e.value.status_code == 503


def test_a_token_for_another_app_is_refused(configured: None, monkeypatch: pytest.MonkeyPatch) -> None:
    from google.oauth2 import id_token
    monkeypatch.setattr(id_token, "verify_oauth2_token", lambda *a, **k: claims(aud="someone-else"))
    with pytest.raises(HTTPException) as e:
        asyncio.run(google_auth.verify_credential("tok"))
    assert e.value.status_code == 401


def test_a_bad_signature_is_a_401_not_a_500(configured: None, monkeypatch: pytest.MonkeyPatch) -> None:
    from google.oauth2 import id_token

    def boom(*a: Any, **k: Any) -> Any:
        raise ValueError("Could not verify token signature.")
    monkeypatch.setattr(id_token, "verify_oauth2_token", boom)
    with pytest.raises(HTTPException) as e:
        asyncio.run(google_auth.verify_credential("tok"))
    assert e.value.status_code == 401


def test_first_google_sign_in_makes_a_passwordless_account() -> None:
    users = FakeUsers()
    user = asyncio.run(google_auth.find_or_create_user(users, {"email": "ali@example.com", "name": "Ali", "sub": "g-1"}))
    assert user["_id"] == 101
    assert users.docs == [{"name": "Ali", "email": "ali@example.com", "password": None, "google_sub": "g-1", "_id": 101}]


def test_an_existing_password_account_is_linked_not_duplicated() -> None:
    users = FakeUsers({"_id": 7, "name": "Ali", "email": "ali@example.com", "password": "hash"})
    user = asyncio.run(google_auth.find_or_create_user(users, {"email": "ali@example.com", "name": "Other", "sub": "g-1"}))
    assert user["_id"] == 7
    assert len(users.docs) == 1
    assert users.docs[0]["password"] == "hash"
    assert users.docs[0]["google_sub"] == "g-1"


# ── endpoints ─────────────────────────────────────────────────────────────────

@pytest.fixture
def client(configured: None, monkeypatch: pytest.MonkeyPatch) -> tuple[TestClient, FakeUsers]:
    from backend import main
    users = FakeUsers({"_id": 7, "name": "Sara", "email": "sara@example.com", "password": None, "google_sub": "g-9"})
    monkeypatch.setattr(main, "users_col", users)
    return TestClient(main.app), users


def test_config_tells_the_page_which_client_id_to_use(client: tuple[TestClient, FakeUsers]) -> None:
    tc, _ = client
    assert tc.get("/api/auth/config").json() == {"google_client_id": CLIENT}


def test_google_endpoint_signs_in_and_returns_our_own_token(client: tuple[TestClient, FakeUsers], monkeypatch: pytest.MonkeyPatch) -> None:
    from backend.auth import decode_token
    from google.oauth2 import id_token
    monkeypatch.setattr(id_token, "verify_oauth2_token", lambda *a, **k: claims())
    tc, users = client
    r = tc.post("/api/auth/google", json={"credential": "tok"})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["email"] == "ali@example.com" and body["name"] == "Ali Khan"
    assert decode_token(body["token"])["email"] == "ali@example.com"
    assert any(d["email"] == "ali@example.com" for d in users.docs)


def test_password_login_on_a_google_account_says_to_use_google(client: tuple[TestClient, FakeUsers]) -> None:
    tc, _ = client
    r = tc.post("/api/auth/login", json={"email": "sara@example.com", "password": "anything"})
    assert r.status_code == 401
    assert "Google" in r.json()["detail"]
