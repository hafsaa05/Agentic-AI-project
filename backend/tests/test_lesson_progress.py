"""The loading screen's live plan: LessonStreamWatcher + research_facts."""

import json

from backend.lesson_progress import LessonStreamWatcher, research_facts, safe_emit

LESSON = json.dumps({
    "title": "The Water Cycle",
    "scenes": [
        {"scene_title": "Where Water Goes", "steps": [
            {"narration": "n", "blocks": [
                {"block": "heading", "text": "Evaporation"},
                {"block": "diagram", "kind": "cycle", "caption": "Water on the move",
                 "stages": [{"text": "Sea"}, {"text": "Cloud"}]},
            ]},
        ]},
        {"scene_title": "Rain \"Returns\"", "steps": [
            {"narration": "n", "blocks": [
                {"block": "para", "text": "Rain falls."},
                {"block": "diagram", "kind": "flow", "caption": "Back to the sea"},
            ]},
        ]},
    ],
})


def _stream(text: str, chunk: int = 7) -> list[dict]:
    events: list[dict] = []
    w = LessonStreamWatcher(events.append)
    w.feed(None)
    for i in range(0, len(text), chunk):
        w.feed(text[i:i + chunk])
    w.finish(text)
    return events


def test_streamed_lesson_yields_its_plan_in_document_order():
    events = _stream(LESSON)
    assert events == [
        {"type": "title", "text": "The Water Cycle"},
        {"type": "scene", "index": 0, "title": "Where Water Goes"},
        {"type": "point", "scene": 0, "text": "Evaporation"},
        {"type": "visual", "scene": 0, "kind": "cycle", "caption": "Water on the move"},
        {"type": "scene", "index": 1, "title": 'Rain "Returns"'},
        {"type": "visual", "scene": 1, "kind": "flow", "caption": "Back to the sea"},
    ]


def test_nothing_is_sent_twice_when_the_final_text_arrives():
    events = _stream(LESSON, chunk=200)
    assert len(events) == len({json.dumps(e, sort_keys=True) for e in events})


def test_non_streaming_rung_fills_the_plan_from_finish_alone():
    events: list[dict] = []
    LessonStreamWatcher(events.append).finish(LESSON)
    assert [e["type"] for e in events] == ["title", "scene", "point", "visual", "scene", "visual"]


def test_half_written_strings_are_held_back():
    events: list[dict] = []
    w = LessonStreamWatcher(events.append)
    w.feed('{"title": "The Wat' + " " * 200)
    assert events == []


def test_a_broken_sink_never_raises():
    def boom(_event):
        raise RuntimeError("client gone")
    safe_emit(boom, {"type": "ping"})
    LessonStreamWatcher(boom).finish(LESSON)


def test_research_facts_keeps_short_sentences_and_drops_headings():
    research = "\n".join([
        "## Key facts",
        "Definitions:",
        "- **Evaporation** turns liquid water into vapour when the sun heats it.",
        "- Evaporation turns liquid water into vapour when the sun heats it.",
        "* Clouds form when rising vapour cools and condenses on dust [1].",
        "short",
        "x" * 400,
    ])
    assert research_facts(research) == [
        "Evaporation turns liquid water into vapour when the sun heats it.",
        "Clouds form when rising vapour cools and condenses on dust.",
    ]


# ── /api/generate-lesson/stream ───────────────────────────────────────────


def _stream_events(monkeypatch, fake_generate) -> list[dict]:
    from fastapi.testclient import TestClient

    from backend import main

    monkeypatch.setattr("backend.lesson_generator.generate_lesson", fake_generate)
    monkeypatch.setattr(main.limiter, "enabled", False)
    client = TestClient(main.app)
    res = client.post("/api/generate-lesson/stream", json={"topic": "water cycle", "name": "Ali"})
    assert res.status_code == 200
    assert res.headers["content-type"].startswith("application/x-ndjson")
    return [json.loads(line) for line in res.text.splitlines() if line]


def test_stream_endpoint_sends_progress_then_the_lesson(monkeypatch):
    async def fake_generate(progress=None, **_kw):
        progress({"type": "stage", "stage": "lesson", "status": "start"})
        progress({"type": "scene", "index": 0, "title": "Where Water Goes"})
        return {"title": "The Water Cycle", "steps": [], "lesson_id": "k"}

    events = _stream_events(monkeypatch, fake_generate)
    assert [e["type"] for e in events] == ["stage", "scene", "lesson"]
    assert events[-1]["lesson"]["title"] == "The Water Cycle"


def test_stream_endpoint_reports_an_unsuitable_topic_as_an_error_event(monkeypatch):
    async def fake_generate(progress=None, **_kw):
        raise ValueError("This topic isn't suitable for an educational lesson.")

    events = _stream_events(monkeypatch, fake_generate)
    assert events == [{
        "type": "error", "status": 422,
        "message": "This topic isn't suitable for an educational lesson.",
    }]
