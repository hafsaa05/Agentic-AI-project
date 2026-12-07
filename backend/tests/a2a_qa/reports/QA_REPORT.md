# A2A QA report

## Summary

The ten QA files contain 178 collected tests covering payloads, executor lifecycle, auth, persistence, client hops, research, fact-checking, lesson generation, narration, and end-to-end protocol behavior. Final run: **172 passed, 1 skipped, 5 strict xfailed, 13 warnings** in 64.15 seconds.

Overall verdict: **not ready to ship**. Five strict xfails are reproducible production defects, including one protocol compatibility failure and one malformed-input crash. No source files were changed.

## parts

Tests: `backend/tests/a2a_qa/test_qa_parts.py` — 18 collected cases including parameterized malformed JSON cases.

Findings:

- **low** — `backend/a2a_agents/protocol.py:119`: plain-text parts are joined without trimming each part. A message containing `"  hello "` and `"world"` becomes `hello \nworld`, which can affect topic matching and prompt text. Test: `test_read_payload_joins_plain_text_and_ignores_blank_lines`. Suggested fix: append `part.text.strip()` for non-empty text parts, or normalize each item before joining.

Improvements: define whether `application/json; charset=utf-8` is a supported JSON media type; currently only the exact `application/json` value is recognized. Keep lesson indexes in JSON text parts, since protobuf data parts represent numbers as floating-point values.

## executor

Tests: `backend/tests/a2a_qa/test_qa_executor.py` — 16 cases.

Findings: no additional defect was isolated in the tested executor paths. Completed, rejected, failed, canceled, progress relay, concurrent execution, artifact, and cleanup behavior passed.

Improvements: add an explicit task-id ownership check to cancellation at the request-handler boundary, and make the late-emitter behavior an explicit contract. The current executor closes the relay before terminal completion, so progress emitted after a handler returns is intentionally dropped.

## auth

Tests: `backend/tests/a2a_qa/test_qa_auth.py` — 23 collected cases.

Findings: no tested authentication bypass was reproduced. Agent cards and health are public, remote unauthenticated RPC is rejected, shared-token comparison uses `hmac.compare_digest`, and personal/MCP tokens remain untrusted.

Improvements: document proxy deployment requirements clearly; authentication currently trusts only the ASGI client address and deliberately ignores forwarded headers. Add audit logging for rejected token attempts without logging token material.

## taskstore

Tests: `backend/tests/a2a_qa/test_qa_taskstore.py` — 15 collected cases.

Findings: no tested Mongo task-store defect was reproduced. State-change write coalescing, breaker behavior, history trimming, eviction/read-back, restart restoration, delete, paging, malformed documents, concurrent saves, and owner-key isolation were exercised.

Improvements: catch malformed persisted protobuf documents in `get()` and return a controlled miss or a typed persistence error; a corrupt document currently propagates a parsing exception. Add metrics for breaker-open reads and Mongo restore failures.

## client

Tests: `backend/tests/a2a_qa/test_qa_client.py` — 18 cases.

Findings: no additional defect was isolated in `call_agent` or the hop fallback paths. Progress sink errors are isolated, supplied clients are not closed, unreachable/failed states are distinct, and prewarm is fire-and-forget.

Improvements: add a bounded retry/backoff policy for transient 5xx responses where the operation is idempotent, and expose the final A2A state in structured logs. The current `missing artifact` error is intentionally generic; a dedicated diagnostic would make remote-agent failures easier to operate.

## research

Tests: `backend/tests/a2a_qa/test_qa_research.py` — 20 collected cases.

Findings:

- **medium** — `backend/a2a_agents/research_agent.py:41-48`: Pydantic models accept and silently discard unknown fields. A caller can believe an option was honored when it was ignored. Test: `test_research_rejects_unknown_fields`. Suggested fix: set `model_config = ConfigDict(extra="forbid")` on A2A input models, or explicitly report ignored fields.

- **medium** — `backend/a2a_agents/research_agent.py:83-85`: Pydantic coerces a string step such as `"0"` into integer `0`. This weakens the lesson-index contract and can hide malformed payloads from generic A2A clients. Test: `test_check_rejects_string_step_index`. Suggested fix: use `StrictInt` for `Line.step` and strict booleans/enums where wire-type fidelity matters.

Improvements: constrain `age_group` to the same enum used by the lesson agent, include an explicit schema/example for plain-text input in the card, and test trace flushing through the actual lifespan shutdown path.

## factcheck

Tests: `backend/tests/a2a_qa/test_qa_factcheck.py` — 19 collected cases.

Findings:

- **high** — `backend/fact_check.py:155`: a `null`/non-object entry in `review["corrections"]` is handled during application but crashes while building the summary because `f.get(...)` is called unconditionally. A model or remote checker returning `[null]` causes lesson generation to fail instead of leaving the lesson unchanged. Test: `test_apply_corrections_ignores_bad_steps_and_non_dict_steps`. Suggested fix: filter `isinstance(f, dict)` before both application and summary construction.

Improvements: deduplicate corrections by step before applying them, record a structured provider-failure usage/error event when `_chat` raises, and make the correction parser reject booleans as step numbers (`bool` is an `int` subclass in Python).

## lesson

Tests: `backend/tests/a2a_qa/test_qa_lesson.py` — 17 cases.

Findings: no additional defect was isolated in the tested lesson-agent and website paths. Validation, sanitization, rate limiting, glyph consumption, A2A preference, RuntimeError fallback, 422 propagation, and ordered stream events passed.

Improvements: validate the A2A lesson artifact before handing it to the website, so a successful but structurally incomplete remote result cannot bypass the in-process generator's validation. Add an explicit request-id field to the lesson-agent prewarm contract instead of deriving it from the returned lesson when absent.

## narration

Tests: `backend/tests/a2a_qa/test_qa_narration.py` — 15 cases.

Findings: no additional defect was isolated. Single-flight recording, cancellation shielding, ordering, 503 stop behavior, 404 continuation, MCP-client skipping, delegation, local synthesis fallback, and usage IDs passed.

Improvements: protect `_inflight` with a small lifecycle helper that removes completed tasks in a `finally` callback even when task cancellation is unusual, and add an explicit maximum lesson-step count at the route layer as well as the agent model.

## integration

Tests: `backend/tests/a2a_qa/test_qa_integration.py` — 15 collected cases.

Findings:

- **medium** — `backend/a2a_agents/protocol.py:550`: `enable_v0_3_compat=True` does not expose the expected `/v0.3` route in the installed A2A v1 SDK. Legacy clients receive 404. Test: `test_v03_compatibility_route_accepts_legacy_version`. Suggested fix: register the SDK's actual v0.3 compatibility route explicitly (or add a compatibility route that forwards to the v1 handler) and verify both route and payload version behavior.

Improvements: add task-list/get/cancel assertions using the same mounted client in the integration module, verify artifact-update-only responses, and include a contract test that compares all three cards against the published A2A v1 required-field matrix.

## Test execution notes

All tests used in-memory ASGI transports, in-memory task stores, fake provider/model/database edges, and `asyncio.run` patterns. No real sockets, MongoDB, or model providers were used. The test suite is intentionally adversarial; the five strict xfails assert correct behavior and should turn green after production fixes.
