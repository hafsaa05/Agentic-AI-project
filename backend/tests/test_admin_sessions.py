"""Admin "Recent sessions": narration must not flood the list as one row per step.

Runs WITHOUT MongoDB — the grouping helper is pure.
"""

from datetime import datetime, timedelta

from backend.main import _narration_session_ids

T0 = datetime(2026, 9, 25, 7, 25)


def ev(rid, agent, minutes, topic="Crypto Currency", language="urdu"):
    return {"request_id": rid, "agent": agent, "topic": topic, "language": language,
            "created_at": T0 + timedelta(minutes=minutes)}


def test_legacy_per_step_narration_attaches_to_its_lesson():
    events = [ev("lesson-1", "topic_researcher", 0), ev("lesson-1", "lesson_generator", 1)]
    events += [ev(f"step-{i}", "narration", 2 + i) for i in range(20)]

    groups = _narration_session_ids(events)

    assert {groups[id(e)] for e in events if e["agent"] == "narration"} == {"lesson-1"}


def test_narration_goes_to_the_latest_earlier_request_not_a_later_one():
    events = [ev("old", "lesson_generator", 0), ev("new", "lesson_generator", 60),
              ev("n1", "narration", 30), ev("n2", "narration", 70)]

    groups = _narration_session_ids(events)

    assert groups[id(events[2])] == "old"
    assert groups[id(events[3])] == "new"


def test_topic_match_ignores_case_and_whitespace():
    events = [ev("l", "lesson_generator", 0, topic="Crypto Currency"),
              ev("n", "narration", 1, topic="  crypto currency ")]
    assert _narration_session_ids(events)[id(events[1])] == "l"


def test_narration_already_filed_under_a_lesson_is_left_alone():
    events = [ev("l", "lesson_generator", 0), ev("l", "narration", 1)]
    assert _narration_session_ids(events) == {}


def test_orphans_without_a_lesson_collapse_into_one_row_per_day():
    events = [ev(f"s{i}", "narration", i) for i in range(5)]

    groups = {_narration_session_ids(events)[id(e)] for e in events}

    assert len(groups) == 1


def test_narration_long_after_the_request_is_not_attached():
    events = [ev("l", "lesson_generator", 0), ev("n", "narration", 60 * 5)]
    assert _narration_session_ids(events)[id(events[1])] != "l"
