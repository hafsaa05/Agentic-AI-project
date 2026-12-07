"""Voice session resume point and live-error classification.

Both exist for one failure: a narration session that dies part-way. Before this,
the server had no way to start anywhere but step 0 and no way to say why it
stopped, so the client's only recovery was to replay the whole lesson.
"""

import pytest

from backend.voice_session import VoiceSession


def _lesson(step_count: int = 6, *, quiz_scene: int | None = None) -> dict:
    """A lesson with two steps per scene, optionally with a quiz on one scene."""
    steps = [
        {"narration": f"Narration {i}.", "scene": i // 2, "scene_title": f"Scene {i // 2}"}
        for i in range(step_count)
    ]
    lesson = {"steps": steps}
    if quiz_scene is not None:
        lesson["quizzes"] = [{
            "scene": quiz_scene,
            "scene_title": f"Scene {quiz_scene}",
            "questions": [{
                "question": "Q?",
                "options": [{"label": "A", "text": "a"}, {"label": "B", "text": "b"}],
                "correct": "A",
            }],
        }]
    return lesson


# ── start_step ────────────────────────────────────────────────────

def test_defaults_to_step_zero():
    session = VoiceSession(_lesson())
    assert session.get_initial_prompt().startswith("Now narrate step 0:")
    assert session.current_step == 0


def test_starts_at_the_requested_step():
    session = VoiceSession(_lesson(), start_step=3)
    prompt = session.get_initial_prompt()
    assert session.current_step == 3
    assert prompt.startswith("Now narrate step 3:")
    assert "Narration 3." in prompt


def test_resumed_session_advances_from_the_resume_point():
    """The step machine must continue from where it resumed, not from 0."""
    session = VoiceSession(_lesson(), start_step=3)
    session.get_initial_prompt()
    result = session.on_turn_complete()
    assert result["action"] == "advance_step"
    assert result["step"] == 4


@pytest.mark.parametrize("requested,expected", [
    (-5, 0),          # negative clamps up
    (0, 0),
    (99, 5),          # past the end clamps to the last step, never IndexError
    (None, 0),        # a client that omits the field
])
def test_start_step_is_clamped(requested, expected):
    session = VoiceSession(_lesson(6), start_step=requested)
    session.get_initial_prompt()
    assert session.current_step == expected


def test_start_step_on_an_empty_lesson_does_not_raise():
    session = VoiceSession({"steps": []}, start_step=4)
    assert session.get_initial_prompt() == "There are no steps to narrate."


def test_resuming_into_a_quiz_scene_still_fires_the_quiz():
    """Scene bookkeeping is precomputed in __init__, so a mid-lesson start must
    not lose the quiz that follows the scene it resumes into."""
    session = VoiceSession(_lesson(6, quiz_scene=1), start_step=3)
    session.get_initial_prompt()          # step 3 = last step of scene 1
    result = session.on_turn_complete()
    assert result["action"] == "start_quiz"
    assert result["scene"] == 1


# ── error classification ──────────────────────────────────────────

@pytest.mark.parametrize("message,expected", [
    ("429 RESOURCE_EXHAUSTED: quota exceeded", "quota_exhausted"),
    ("API key not valid", "quota_exhausted"),
    ("403 PERMISSION_DENIED", "quota_exhausted"),
    ("503 UNAVAILABLE: model is overloaded", "provider_unavailable"),
    ("504 gateway timeout", "internal"),
    ("something else entirely", "internal"),
])
def test_classify_voice_error(message, expected):
    from backend.main import classify_voice_error
    assert classify_voice_error(RuntimeError(message)) == expected
