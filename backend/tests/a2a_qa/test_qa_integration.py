from __future__ import annotations

import asyncio

import httpx
import pytest
from a2a.server.tasks import InMemoryTaskStore

from backend import config
from backend.a2a_agents import hops, lesson_agent, narration_agent, protocol, research_agent


LESSON_ID = "b" * 64


def run(coro): return asyncio.run(coro)


@pytest.fixture
def mounted(monkeypatch):
    monkeypatch.setattr(config, "A2A_ENABLED", True); monkeypatch.setattr(config, "A2A_TOKEN", "")
    monkeypatch.setattr(config, "A2A_FACT_CHECK", True); monkeypatch.setattr(config, "NARRATION_TTS_ENABLED", True)
    protocol._down_until.clear(); narration_agent._inflight.clear()
    calls = {"research": [], "check": [], "render": []}
    async def research(topic, **kw):
        calls["research"].append(topic)
        if kw.get("progress"): kw["progress"]({"type": "facts", "items": [topic]})
        return {"text": f"facts:{topic}", "grounded": True, "facts": [topic]}
    async def check(**kw): calls["check"].append(kw); return {"corrections": [], "checked": len(kw["lines"])}
    async def generate(**kw):
        research_result = await kw["research_fn"](kw["topic"], web_search=kw["web_search"], progress=kw["progress"])
        if kw.get("progress"): kw["progress"]({"type": "stage", "stage": "lesson", "status": "done"})
        if kw.get("review_fn"):
            await kw["review_fn"](topic=kw["topic"], research=research_result["text"], lines=[{"step": 0, "text": "A fact"}], language=kw["language"], request_id="r")
        return {"title": kw["topic"], "steps": [{"narration": "A fact"}], "lesson_id": LESSON_ID, "request_id": "r"}
    async def render(*a, **k): calls["render"].append(a[1]); return b"wav", False
    async def peek(_): return {"lesson": {"steps": [{"narration": "a"}, {"narration": "b"}]}}
    monkeypatch.setattr("backend.lesson_generator.run_research", research)
    monkeypatch.setattr("backend.lesson_generator.generate_lesson", generate)
    monkeypatch.setattr("backend.fact_check.check_lesson", check)
    monkeypatch.setattr("backend.narration_api.render_step", render)
    monkeypatch.setattr("backend.lesson_cache.peek_lesson", peek)
    monkeypatch.setattr("backend.observability.create_trace", lambda *a, **k: None)
    monkeypatch.setattr("backend.observability.flush", lambda: None)
    apps = {config.A2A_RESEARCH_URL: research_agent.create_app(InMemoryTaskStore()), config.A2A_LESSON_URL: lesson_agent.create_app(InMemoryTaskStore()), config.A2A_NARRATION_URL: narration_agent.create_app(InMemoryTaskStore())}
    monkeypatch.setattr(protocol, "http_mounts", {url: httpx.ASGITransport(app=app) for url, app in apps.items()})
    return apps, calls


def test_full_three_agent_chain_returns_lesson_and_check(mounted):
    result = run(hops.ask_lesson_agent({"topic": "tides", "web_search": True}))
    assert result["title"] == "tides" and mounted[1]["research"] == ["tides"] and len(mounted[1]["check"]) == 1


def test_several_lessons_can_run_concurrently(mounted):
    async def go(): return await asyncio.gather(*(hops.ask_lesson_agent({"topic": f"topic-{i}"}) for i in range(5)))
    results = run(go())
    assert [r["title"] for r in results] == [f"topic-{i}" for i in range(5)]


def test_research_down_falls_back_without_breaking_lesson(mounted, monkeypatch):
    mounts, calls = mounted; mounts.pop(config.A2A_RESEARCH_URL); monkeypatch.setattr(config, "A2A_RESEARCH_URL", "http://qa-research-down")
    protocol._down_until.clear()
    result = run(hops.ask_lesson_agent({"topic": "down-research"}))
    assert result["title"] == "down-research" and calls["research"] == ["down-research"]


def test_lesson_down_returns_none_to_website(mounted, monkeypatch):
    monkeypatch.setattr(config, "A2A_LESSON_URL", "http://qa-lesson-down"); protocol._down_until.clear()
    assert run(hops.ask_lesson_agent({"topic": "x"})) is None


def test_narration_down_falls_back_to_false(mounted, monkeypatch):
    monkeypatch.setattr(config, "A2A_NARRATION_URL", "http://qa-narration-down"); protocol._down_until.clear()
    assert run(hops.narration_speak(LESSON_ID, 0)) is False


def test_progress_survives_research_and_lesson_hops(mounted):
    seen = []
    result = run(hops.ask_lesson_agent({"topic": "progress"}, progress=seen.append))
    assert result and [e["type"] for e in seen] == ["facts", "stage"]


def test_cards_are_a2a_v1_complete(mounted):
    for app in mounted[0].values():
        # The route is the authoritative JSON representation.
        async def get():
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://qa") as http: return (await http.get("/.well-known/agent-card.json")).json()
        card = run(get())
        for key in ["name", "description", "version", "supportedInterfaces", "capabilities", "defaultInputModes", "defaultOutputModes", "skills", "securitySchemes", "securityRequirements"]: assert key in card
        assert all({"id", "name", "description", "tags"}.issubset(skill) for skill in card["skills"])
        assert card["supportedInterfaces"][0]["protocolBinding"] == "JSONRPC"


def test_json_rpc_unknown_method_returns_protocol_error(mounted):
    app = next(iter(mounted[0].values()))
    async def go():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://qa") as http: return await http.post("/", json={"jsonrpc": "2.0", "id": 1, "method": "NoSuchMethod", "params": {}})
    response = run(go())
    assert response.status_code in (400, 404) or "error" in response.text


def test_malformed_json_is_rejected(mounted):
    app = next(iter(mounted[0].values()))
    async def go():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://qa") as http: return await http.post("/", content=b"not json", headers={"content-type": "application/json"})
    response = run(go())
    assert response.status_code == 200 and "-32700" in response.text


def test_missing_json_rpc_params_is_rejected(mounted):
    app = next(iter(mounted[0].values()))
    async def go():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://qa") as http: return await http.post("/", json={"jsonrpc": "2.0", "id": 1, "method": "SendMessage"})
    response = run(go())
    assert response.status_code >= 400 or "error" in response.text


def test_v03_client_is_served_on_the_same_endpoint(mounted):
    # A2A v0.3 clients post `message/send` to the agent's one URL; the SDK answers in v0.3 shape.
    app = next(iter(mounted[0].values()))
    body = {"jsonrpc": "2.0", "id": 1, "method": "message/send", "params": {"message": {
        "kind": "message", "messageId": "m1", "role": "user", "parts": [{"kind": "text", "text": "hello"}]}}}
    async def go():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://qa") as http:
            return await http.post("/", json=body)
    r = run(go())
    assert r.status_code == 200
    assert r.json().get("error", {}).get("code") != -32601  # -32601 = method not found


def test_launcher_agent_table_and_port_resolution(mounted):
    from backend.a2a_agents import __main__ as launcher
    from backend.a2a_agents.runtime import port_of
    assert set(launcher.AGENTS) == {"research", "lesson", "narration"}
    assert port_of("http://x:8102") == 8102 and port_of("https://x") == 443
    assert launcher._url("research") == config.A2A_RESEARCH_URL


def test_launcher_cards_summary_uses_faked_fetch(monkeypatch, mounted, capsys):
    from backend.a2a_agents import __main__ as launcher
    async def card(url): return {"name": url, "version": "1", "skills": [{"id": "x"}]}
    monkeypatch.setattr("backend.a2a_agents.protocol.fetch_card", card)
    assert run(launcher.show_cards()) == 0
    assert "UP" in capsys.readouterr().out


def test_launcher_cards_json_mode_uses_faked_fetch(monkeypatch, capsys):
    from backend.a2a_agents import __main__ as launcher
    async def card(url): return {"name": "x", "skills": []}
    monkeypatch.setattr("backend.a2a_agents.protocol.fetch_card", card)
    assert launcher.main(["cards", "--json"]) == 0
    assert '"name": "x"' in capsys.readouterr().out


def test_each_agent_exposes_health_without_auth(mounted):
    async def go(app):
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app, client=("203.0.113.9", 1)), base_url="http://qa") as http: return await http.get("/health")
    responses = [run(go(app)) for app in mounted[0].values()]
    assert all(r.status_code == 200 and r.json()["ok"] for r in responses)
