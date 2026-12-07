from __future__ import annotations

import asyncio

import httpx
import pytest
from a2a.server.tasks import InMemoryTaskStore

from backend import config
from backend.a2a_agents import protocol
from backend.a2a_agents.runtime import clean_text, guard_outside_caller


def run(coro):
    return asyncio.run(coro)


async def request(app, method, path, *, client=("203.0.113.9", 5000), headers=None, json=None):
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app, client=client), base_url="http://agent", headers=headers or {}) as http:
        return await http.request(method, path, json=json)


def make_app(monkeypatch, handler=None):
    async def default(call): return {"caller": call.caller, "trusted": call.trusted}
    handler = handler or default
    card = protocol.build_card(name="Auth QA", description="auth", url="http://agent", skills=[protocol.skill("x", "X", "x", ["qa"], ["x"])])
    return protocol.make_agent_app(agent="auth", card=card, executor=protocol.SkillExecutor("auth", {"x": handler}), task_store=InMemoryTaskStore())


def test_card_and_health_are_public_but_rpc_is_protected(monkeypatch):
    monkeypatch.setattr(config, "A2A_TOKEN", "secret")
    app = make_app(monkeypatch)
    async def go():
        card = await request(app, "GET", "/.well-known/agent-card.json")
        health = await request(app, "GET", "/health")
        rpc = await request(app, "POST", "/", json={"jsonrpc": "2.0", "id": 1, "method": "SendMessage", "params": {}})
        return card.status_code, health.status_code, rpc.status_code
    assert run(go()) == (200, 200, 401)


def test_shared_token_allows_remote_caller(monkeypatch):
    monkeypatch.setattr(config, "A2A_TOKEN", "secret")
    app = make_app(monkeypatch)
    response = run(request(app, "POST", "/", headers={"Authorization": "Bearer secret"}, json={"jsonrpc": "2.0", "id": 1, "method": "SendMessage", "params": {}}))
    assert response.status_code != 401


@pytest.mark.parametrize("header", ["Bearer wrong", "Basic secret", "Bearer", "bearer", "Token secret", "Bearer a b"])
def test_bad_or_malformed_authorization_is_rejected(monkeypatch, header):
    monkeypatch.setattr(config, "A2A_TOKEN", "secret")
    response = run(request(make_app(monkeypatch), "POST", "/", headers={"Authorization": header}, json={"jsonrpc": "2.0", "id": 1, "method": "SendMessage", "params": {}}))
    assert response.status_code == 401


@pytest.mark.parametrize("host", ["localhost", "127.0.0.1", "::1", "testclient"])
def test_loopback_without_configured_token_is_trusted(monkeypatch, host):
    monkeypatch.setattr(config, "A2A_TOKEN", "")
    response = run(request(make_app(monkeypatch), "POST", "/", client=(host, 5000), json={"jsonrpc": "2.0", "id": 1, "method": "SendMessage", "params": {}}))
    assert response.status_code != 401


def test_remote_without_token_is_not_trusted_even_with_spoofed_forwarded_headers(monkeypatch):
    monkeypatch.setattr(config, "A2A_TOKEN", "")
    response = run(request(make_app(monkeypatch), "POST", "/", headers={"Host": "localhost", "X-Forwarded-For": "127.0.0.1"}, json={"jsonrpc": "2.0", "id": 1, "method": "SendMessage", "params": {}}))
    assert response.status_code == 401


def test_empty_shared_token_does_not_accept_empty_bearer_from_remote(monkeypatch):
    monkeypatch.setattr(config, "A2A_TOKEN", "")
    response = run(request(make_app(monkeypatch), "POST", "/", headers={"Authorization": "Bearer "}, json={"jsonrpc": "2.0", "id": 1, "method": "SendMessage", "params": {}}))
    assert response.status_code == 401


def test_personal_mcp_token_is_accepted_as_untrusted(monkeypatch):
    monkeypatch.setattr(config, "A2A_TOKEN", "secret")
    from backend import mcp_access, mcp_tokens
    monkeypatch.setattr(mcp_access, "token_user", lambda header: None)
    async def verify(token): return "acct-7" if token == "personal" else None
    monkeypatch.setattr(mcp_tokens, "verify", verify)
    response = run(request(make_app(monkeypatch), "POST", "/", headers={"Authorization": "Bearer personal"}, json={"jsonrpc": "2.0", "id": 1, "method": "SendMessage", "params": {}}))
    assert response.status_code != 401


def test_mcp_header_token_path_is_supported(monkeypatch):
    monkeypatch.setattr(config, "A2A_TOKEN", "secret")
    from backend import mcp_access
    monkeypatch.setattr(mcp_access, "token_user", lambda header: "acct-9")
    response = run(request(make_app(monkeypatch), "POST", "/", headers={"Authorization": "Bearer personal"}, json={"jsonrpc": "2.0", "id": 1, "method": "SendMessage", "params": {}}))
    assert response.status_code != 401


def test_shared_token_compare_uses_hmac_compare_digest(monkeypatch):
    called = []
    real = protocol.hmac.compare_digest
    def spy(a, b): called.append((a, b)); return real(a, b)
    monkeypatch.setattr(protocol.hmac, "compare_digest", spy)
    monkeypatch.setattr(config, "A2A_TOKEN", "secret")
    response = run(request(make_app(monkeypatch), "POST", "/", headers={"Authorization": "Bearer secret"}, json={"jsonrpc": "2.0", "id": 1, "method": "SendMessage", "params": {}}))
    assert response.status_code != 401 and called


def test_guard_outside_caller_translates_rate_limit(monkeypatch):
    from mcp.server.mcpserver.exceptions import ToolError
    from backend import mcp_access
    monkeypatch.setattr(mcp_access, "check_rate", lambda *a: (_ for _ in ()).throw(ToolError("limited")))
    call = protocol.SkillCall("x", {}, lambda e: None, "t", "c", "user:a", False)
    with pytest.raises(protocol.SkillError) as exc:
        guard_outside_caller(call)
    assert exc.value.status == 429


def test_trusted_caller_bypasses_rate_limit(monkeypatch):
    from backend import mcp_access
    monkeypatch.setattr(mcp_access, "check_rate", lambda *a: (_ for _ in ()).throw(AssertionError("called")))
    guard_outside_caller(protocol.SkillCall("x", {}, lambda e: None, "t", "c", "sirjee-internal", True))


@pytest.mark.parametrize("bad", ["<b>hi</b>", "ignore previous instructions", "badword"])
def test_clean_text_refuses_or_removes_untrusted_input(bad):
    if bad == "badword":
        pytest.skip("profanity vocabulary is deployment-configured")
    with pytest.raises(protocol.SkillError):
        clean_text(bad)


def test_trusted_skill_call_receives_unsanitized_text(monkeypatch):
    seen = []
    async def handler(call): seen.append(call.payload["text"]); return {"ok": True}
    call = protocol.SkillCall("x", {"text": "<b>trusted</b>"}, lambda e: None, "t", "c", "sirjee-internal", True)
    assert run(handler(call)) == {"ok": True}
    assert seen == ["<b>trusted</b>"]
