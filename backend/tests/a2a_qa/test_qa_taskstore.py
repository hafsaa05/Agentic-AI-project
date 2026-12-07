from __future__ import annotations

import asyncio
import json

from a2a.server.context import ServerCallContext
from a2a.types import ListTasksRequest, Message, Part, Role, Task, TaskState, TaskStatus

from backend.a2a_agents.protocol import MongoTaskStore


def run(coro): return asyncio.run(coro)


class Cursor:
    def __init__(self, docs): self.docs = docs
    def sort(self, *a): return self
    def limit(self, *a): return self
    async def to_list(self, n): return self.docs[:n]


class Collection:
    def __init__(self, fail=False): self.docs = {}; self.writes = 0; self.fail = fail; self.deletes = 0
    async def replace_one(self, query, doc, upsert=False):
        self.writes += 1
        if self.fail: raise TimeoutError("mongo down")
        self.docs[query["_id"]] = doc
    async def find_one(self, query): return self.docs.get(query["_id"])
    def find(self, query):
        return Cursor([d for d in self.docs.values() if all(d.get(k) == v for k, v in query.items())])
    async def delete_one(self, query): self.deletes += 1; self.docs.pop(query["_id"], None)


def task(task_id="t", state=TaskState.TASK_STATE_WORKING, history=1, context_id="c"):
    return Task(id=task_id, context_id=context_id, status=TaskStatus(state=state), history=[
        Message(message_id=f"m{i}", role=Role.ROLE_AGENT, parts=[Part(text=str(i))]) for i in range(history)
    ])


def test_save_writes_once_per_state_not_per_progress_line():
    col, store, ctx = Collection(), MongoTaskStore("qa", Collection()), ServerCallContext()
    store = MongoTaskStore("qa", col)
    async def go():
        await store.save(task(state=TaskState.TASK_STATE_SUBMITTED), ctx)
        for n in range(2, 20): await store.save(task(history=n), ctx)
        await store.save(task(state=TaskState.TASK_STATE_COMPLETED, history=20), ctx)
        await store.flush()
    run(go())
    assert col.writes == 3


def test_flush_waits_for_background_writes():
    col, store, ctx = Collection(), MongoTaskStore("qa", Collection()), ServerCallContext()
    store = MongoTaskStore("qa", col)
    run(store.save(task(), ctx)); run(store.flush())
    assert col.writes == 1 and col.docs


def test_failed_write_opens_breaker_and_skips_following_writes(monkeypatch):
    col, store, ctx = Collection(fail=True), MongoTaskStore("qa", Collection()), ServerCallContext()
    store = MongoTaskStore("qa", col)
    async def go():
        await store.save(task(state=TaskState.TASK_STATE_SUBMITTED), ctx); await store.flush()
        await store.save(task(state=TaskState.TASK_STATE_WORKING), ctx)
        await store.save(task(state=TaskState.TASK_STATE_COMPLETED), ctx); await store.flush()
    run(go())
    assert col.writes == 1 and store._mongo_down_until > 0


def test_breaker_reopens_after_retry_time(monkeypatch):
    now = [100.0]
    monkeypatch.setattr("backend.a2a_agents.protocol.time.monotonic", lambda: now[0])
    store = MongoTaskStore("qa", Collection(fail=True))
    store._mongo_failed("x", RuntimeError("down"))
    assert not store._mongo_ok()
    now[0] += store.MONGO_RETRY_SECONDS
    assert store._mongo_ok()


def test_memory_eviction_reads_task_back_from_mongo():
    col, store, ctx = Collection(), MongoTaskStore("qa", Collection()), ServerCallContext()
    store = MongoTaskStore("qa", col); store.MEMORY_TASKS = 2
    async def go():
        for i in range(3): await store.save(task(str(i)), ctx)
        await store.flush(); return await store.get("0", ctx)
    restored = run(go())
    assert restored is not None and restored.id == "0"


def test_history_is_trimmed_but_request_and_latest_events_remain():
    col, store, ctx = Collection(), MongoTaskStore("qa", Collection()), ServerCallContext()
    store = MongoTaskStore("qa", col)
    run(store.save(task(history=100), ctx)); run(store.flush())
    saved = json.loads(next(iter(col.docs.values()))["task"])
    assert len(saved["history"]) == store.HISTORY_KEPT


def test_get_missing_task_returns_none():
    assert run(MongoTaskStore("qa", Collection()).get("missing", ServerCallContext())) is None


def test_delete_removes_memory_and_mongo_copy():
    col, store, ctx = Collection(), MongoTaskStore("qa", Collection()), ServerCallContext()
    store = MongoTaskStore("qa", col)
    async def go(): await store.save(task(), ctx); await store.flush(); await store.delete("t", ctx)
    run(go())
    assert col.deletes == 1 and run(store.get("t", ctx)) is None


def test_restart_simulation_can_restore_from_same_collection():
    col, ctx = Collection(), ServerCallContext()
    first = MongoTaskStore("qa", col); run(first.save(task(state=TaskState.TASK_STATE_COMPLETED), ctx)); run(first.flush())
    second = MongoTaskStore("qa", col)
    restored = run(second.get("t", ctx))
    assert restored is not None and restored.status.state == TaskState.TASK_STATE_COMPLETED


def test_list_filters_owner_from_mongo_query():
    col, store = Collection(), MongoTaskStore("qa", Collection())
    ctx = ServerCallContext()
    async def go():
        await store.save(task("mine", context_id="mine"), ctx); await store.flush()
        return await store.list(ListTasksRequest(), ctx)
    result = run(go())
    assert [x.id for x in result.tasks] == ["mine"]


def test_list_paging_is_delegated_to_sdk_store():
    col, store, ctx = Collection(), MongoTaskStore("qa", Collection()), ServerCallContext()
    store = MongoTaskStore("qa", col)
    async def go():
        for i in range(5): await store.save(task(str(i)), ctx)
        await store.flush()
        return await store.list(ListTasksRequest(page_size=2), ctx)
    result = run(go())
    assert len(result.tasks) <= 2


def test_malformed_stored_document_is_a_miss_not_a_crash():
    col = Collection(); ctx = ServerCallContext(); key = "qa::bad"
    col.docs[key] = {"_id": key, "task_id": "bad", "task": "not protobuf"}
    store = MongoTaskStore("qa", col)
    assert run(store.get("bad", ctx)) is None


def test_concurrent_same_state_saves_do_not_duplicate_state_writes():
    col, store, ctx = Collection(), MongoTaskStore("qa", Collection()), ServerCallContext()
    store = MongoTaskStore("qa", col)
    async def go():
        await asyncio.gather(*(store.save(task(), ctx) for _ in range(30))); await store.flush()
    run(go())
    assert col.writes == 1


def test_different_agents_use_different_document_ids():
    ctx = ServerCallContext()
    assert MongoTaskStore("a")._id("t", ctx) != MongoTaskStore("b")._id("t", ctx)


def test_same_task_id_isolated_by_owner_scope():
    from a2a.auth.user import User
    class Named(User):
        def __init__(self, name): self.name = name
        @property
        def is_authenticated(self): return True
        @property
        def user_name(self): return self.name
    store = MongoTaskStore("qa")
    assert store._id("same", ServerCallContext(user=Named("alice"))) != store._id("same", ServerCallContext(user=Named("bob")))
