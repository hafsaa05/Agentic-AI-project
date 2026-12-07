"""MongoTaskStore: copies reach Mongo in state order, and an outage is caught up."""

from __future__ import annotations

import asyncio
from typing import Any

from a2a.server.context import ServerCallContext
from a2a.types import Task, TaskState, TaskStatus

from backend.a2a_agents.protocol import MongoTaskStore


class SlowFirstCollection:
    """The first write is slow; later ones are instant. Records what landed, in order."""

    def __init__(self) -> None:
        self.docs: dict[str, dict] = {}
        self.landed: list[str] = []
        self.calls = 0
        self.fail = False

    async def replace_one(self, flt: dict, doc: dict, upsert: bool = False) -> None:
        self.calls += 1
        if self.fail:
            raise ConnectionError("mongo down")
        if self.calls == 1:
            await asyncio.sleep(0.05)
        self.docs[flt["_id"]] = doc
        self.landed.append(doc["state"])

    async def find_one(self, flt: dict) -> Any:
        return self.docs.get(flt["_id"])


def _task(state: int) -> Task:
    return Task(id="t1", context_id="c1", status=TaskStatus(state=state))


def test_a_slow_early_write_never_overwrites_a_later_state() -> None:
    async def go() -> SlowFirstCollection:
        col = SlowFirstCollection()
        store = MongoTaskStore("qa", col)
        ctx = ServerCallContext()
        await store.save(_task(TaskState.TASK_STATE_WORKING), ctx)
        await store.save(_task(TaskState.TASK_STATE_COMPLETED), ctx)
        await store.flush()
        return col
    col = asyncio.run(go())
    assert col.landed == ["TASK_STATE_WORKING", "TASK_STATE_COMPLETED"]
    assert next(iter(col.docs.values()))["state"] == "TASK_STATE_COMPLETED"


def test_a_state_missed_during_an_outage_is_written_on_the_next_save(monkeypatch) -> None:
    from backend.a2a_agents import protocol

    now = [100.0]
    monkeypatch.setattr(protocol.time, "monotonic", lambda: now[0])

    async def go() -> SlowFirstCollection:
        col = SlowFirstCollection()
        col.calls = 1  # no slow first write here
        store = MongoTaskStore("qa", col)
        ctx = ServerCallContext()
        col.fail = True
        await store.save(_task(TaskState.TASK_STATE_WORKING), ctx)
        await store.flush()  # fails: breaker opens
        col.fail = False
        await store.save(_task(TaskState.TASK_STATE_WORKING), ctx)  # breaker open: skipped, not "kept"
        now[0] += store.MONGO_RETRY_SECONDS + 1
        await store.save(_task(TaskState.TASK_STATE_WORKING), ctx)  # same state, but never written: write now
        await store.flush()
        return col
    col = asyncio.run(go())
    assert col.landed == ["TASK_STATE_WORKING"]


def test_tasks_read_back_from_mongo_count_against_the_memory_limit() -> None:
    async def go() -> MongoTaskStore:
        col = SlowFirstCollection()
        col.calls = 1
        store = MongoTaskStore("qa", col)
        store.MEMORY_TASKS = 3
        ctx = ServerCallContext()
        for i in range(6):
            await store.save(Task(id=f"t{i}", context_id="c", status=TaskStatus(state=TaskState.TASK_STATE_COMPLETED)), ctx)
        await store.flush()
        # t0..t2 were evicted from memory; reading them back must evict others, not grow memory
        for i in range(3):
            assert (await store.get(f"t{i}", ctx)) is not None
        return store
    store = asyncio.run(go())
    assert len(store._order) == 3



def test_shutdown_waits_for_the_last_task_copies() -> None:
    from backend.a2a_agents import protocol, research_agent

    col = SlowFirstCollection()  # the first write takes 50 ms
    store = MongoTaskStore("qa", col)
    app = protocol.make_agent_app(agent="qa", card=research_agent.CARD,
                                  executor=protocol.SkillExecutor("qa", {"x": None}), task_store=store)

    async def go() -> None:
        async with app.router.lifespan_context(app):
            # a task finishes just as the server is told to stop
            await store.save(_task(TaskState.TASK_STATE_COMPLETED), ServerCallContext())
            assert col.landed == []  # still on its way
    asyncio.run(go())
    assert col.landed == ["TASK_STATE_COMPLETED"]
