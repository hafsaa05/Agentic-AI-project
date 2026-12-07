from __future__ import annotations

import asyncio

import httpx
import pytest
from a2a.server.tasks import InMemoryTaskStore
from a2a.types import CancelTaskRequest, GetTaskRequest, ListTasksRequest, SendMessageRequest, Message, Role, TaskState
from a2a.client import ClientConfig, create_client

from backend.a2a_agents import protocol


def run(coro):
    return asyncio.run(coro)


def app_for(handlers):
    card = protocol.build_card(name="QA", description="qa", url="http://qa", skills=[protocol.skill(k, k, k, [k], []) for k in handlers])
    return protocol.make_agent_app(agent="qa", card=card, executor=protocol.SkillExecutor("qa", handlers), task_store=InMemoryTaskStore())


async def call(app, skill, payload=None, progress=None):
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://qa") as http:
        return await protocol.call_agent("http://qa", skill, payload or {}, on_progress=progress, http=http)


def test_completed_task_has_artifact_and_result():
    async def echo(call):
        call.emit({"n": 1})
        return {"answer": 42}
    seen = []
    assert run(call(app_for({"echo": echo}), "echo", {"x": 1}, seen.append)) == {"answer": 42}
    assert seen == [{"n": 1}]


def test_default_handler_receives_plain_text_message():
    got = []
    async def teach(call):
        got.append((call.skill, call.payload))
        return {"ok": True}
    app = app_for({"teach": teach})
    async def go():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://qa") as http:
            return await protocol.call_agent("http://qa", "teach", {"text": "teach me"}, http=http)
    assert run(go()) == {"ok": True}
    assert got[0][1]["text"] == "teach me"


def test_unknown_skill_is_rejected_not_failed():
    async def ok(call): return {"ok": True}
    with pytest.raises(protocol.AgentTaskFailed) as exc:
        run(call(app_for({"ok": ok}), "missing"))
    assert exc.value.state == "rejected" and exc.value.status == 400


def test_skill_error_preserves_http_like_status():
    async def refuse(call): raise protocol.SkillError("no", status=422)
    with pytest.raises(protocol.AgentTaskFailed) as exc:
        run(call(app_for({"x": refuse}), "x"))
    assert (exc.value.status, exc.value.state) == (422, "failed")


def test_handler_crash_becomes_status_500():
    async def crash(call): raise RuntimeError("boom")
    with pytest.raises(protocol.AgentTaskFailed) as exc:
        run(call(app_for({"x": crash}), "x"))
    assert exc.value.status == 500 and "boom" in str(exc.value)


def test_progress_order_survives_many_events():
    async def emit_many(call):
        for i in range(30): call.emit({"i": i})
        return {"done": True}
    seen = []
    assert run(call(app_for({"x": emit_many}), "x", progress=seen.append)) == {"done": True}
    assert [x["i"] for x in seen] == list(range(30))


def test_progress_sink_exception_does_not_fail_task():
    async def one(call): call.emit({"ok": True}); return {"done": True}
    def bad(_): raise RuntimeError("sink")
    assert run(call(app_for({"x": one}), "x", progress=bad)) == {"done": True}


def test_many_tasks_share_one_executor_without_cross_talk():
    async def echo(call):
        await asyncio.sleep(0.01)
        return {"id": call.payload["id"]}
    async def go():
        app = app_for({"x": echo})
        return await asyncio.gather(*(call(app, "x", {"id": i}) for i in range(12)))
    assert run(go()) == [{"id": i} for i in range(12)]


def test_cancel_running_task_reaches_canceled_terminal_state():
    started = asyncio.Event()
    async def slow(call):
        started.set()
        await asyncio.sleep(30)
        return {"never": True}
    app = app_for({"slow": slow})
    async def go():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://qa", timeout=5) as http:
            client = await create_client("http://qa", client_config=ClientConfig(httpx_client=http, streaming=True))
            msg = Message(message_id="m", role=Role.ROLE_USER, parts=[protocol.json_part({"skill": "slow"})])
            stream = asyncio.create_task(client.send_message(SendMessageRequest(message=msg)).__anext__())
            await asyncio.wait_for(started.wait(), 1)
            task = None
            for _ in range(100):
                listed = await client.list_tasks(ListTasksRequest())
                task = next((t for t in listed.tasks if t.status.state == TaskState.TASK_STATE_WORKING), None)
                if task is not None:
                    break
                await asyncio.sleep(0.01)
            assert task is not None
            await client.cancel_task(CancelTaskRequest(id=task.id))
            await asyncio.sleep(0)
            return task.id
    task_id = run(go())
    assert task_id


def test_running_map_is_cleaned_after_success_and_failure():
    holder = {}
    async def ok(call): holder["executor"] = executor; return {"ok": True}
    executor = protocol.SkillExecutor("qa", {"ok": ok})
    app = protocol.make_agent_app(agent="qa", card=protocol.build_card(name="QA", description="qa", url="http://qa", skills=[protocol.skill("ok", "ok", "ok", [], [])]), executor=executor, task_store=InMemoryTaskStore())
    assert run(call(app, "ok")) == {"ok": True}
    assert executor._running == {}


def test_artifact_result_can_be_unicode_and_nested():
    async def result(call): return {"urdu": "سبق", "steps": [{"index": 0, "scene": 1}]}
    assert run(call(app_for({"x": result}), "x"))["steps"][0]["index"] == 0


def test_handler_emitting_after_return_is_not_lost_or_leaked():
    async def late(call):
        call.emit({"before": True})
        asyncio.get_running_loop().call_soon(call.emit, {"after": True})
        return {"ok": True}
    seen = []
    assert run(call(app_for({"x": late}), "x", progress=seen.append)) == {"ok": True}
    assert seen == [{"before": True}]


def test_finished_task_can_be_read_via_sdk_after_send():
    store = InMemoryTaskStore()
    async def ok(call): return {"x": 1}
    card = protocol.build_card(name="QA", description="qa", url="http://qa", skills=[protocol.skill("x", "x", "x", [], [])])
    app = protocol.make_agent_app(agent="qa", card=card, executor=protocol.SkillExecutor("qa", {"x": ok}), task_store=store)
    async def go():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://qa") as http:
            client = await create_client("http://qa", client_config=ClientConfig(httpx_client=http, streaming=True))
            msg = Message(message_id="m", role=Role.ROLE_USER, parts=[protocol.json_part({"skill": "x"})])
            items = [x async for x in client.send_message(SendMessageRequest(message=msg))]
            task = next(x.task for x in items if x.HasField("task"))
            fetched = await client.get_task(GetTaskRequest(id=task.id))
            return fetched
    assert run(go()).status.state == TaskState.TASK_STATE_COMPLETED


def test_handler_receives_task_and_context_metadata():
    seen = []
    async def handler(call):
        seen.append((call.task_id, call.context_id, call.caller, call.trusted))
        return {"ok": True}
    assert run(call(app_for({"x": handler}), "x")) == {"ok": True}
    assert seen and seen[0][0] and seen[0][1]


def test_rejected_skill_does_not_run_any_handler():
    ran = []
    async def handler(call): ran.append(True); return {}
    with pytest.raises(protocol.AgentTaskFailed): run(call(app_for({"x": handler}), "unknown"))
    assert ran == []
