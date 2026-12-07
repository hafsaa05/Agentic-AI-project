"""Quiz validation, and what it costs to be strict about it.

The checkpoint quiz is the one part of a lesson that arrives from a SECOND model
call, so it fails on its own schedule. It used to fail all-or-nothing: the caller
in generate_lesson turns any exception into "continuing without quizzes", so one
question whose `correct` field read "medium" took every checkpoint in the lesson
down with it. These tests pin both halves of the fix — repair what is recoverable,
and drop only the checkpoint that is not.
"""
import pytest

from backend.lesson_generator import coerce_correct, validate_quizzes


def _question(correct="A", **over) -> dict:
    q = {
        "question": "Which bond transfers an electron outright?",
        "options": [
            {"label": "A", "text": "Ionic"},
            {"label": "B", "text": "Covalent"},
            {"label": "C", "text": "Metallic"},
            {"label": "D", "text": "Hydrogen"},
        ],
        "correct": correct,
        "difficulty": "easy",
        "explanation": "One atom takes the electron.",
    }
    q.update(over)
    return q


def _quiz(scene=1, questions=None) -> dict:
    return {
        "scene": scene,
        "scene_title": "Checkpoint",
        "questions": questions if questions is not None else [_question() for _ in range(3)],
    }


# ── coerce_correct ─────────────────────────────────────────────────


@pytest.mark.parametrize("written, expected", [
    ("A", "A"),
    ("b", "B"),
    ("C)", "C"),
    ("(D)", "D"),
    (" B ", "B"),
    ("Option C", "C"),
    ("Answer: D", "D"),
    ("Covalent", "B"),      # the answer written out instead of labelled
    ("covalent", "B"),      # ... and not in the casing the options used
    (2, "C"),               # a 0-based index, the other common JSON convention
    ("2", "C"),
])
def test_recovers_the_answer_from_the_shapes_models_actually_write(written, expected):
    assert coerce_correct(_question(correct=written)) == expected


@pytest.mark.parametrize("written", [
    "medium",       # contains a D
    "background",   # contains an A and a B
    "none of these",
    "",
    None,
    True,           # bool is an int in Python — must not read as index 1
    7,
    -1,
    ["A"],
])
def test_refuses_to_invent_an_answer_it_cannot_actually_read(written):
    """Guessing here is worse than dropping the question: a wrong `correct`
    marks the learner wrong for answering right, and nothing reports it."""
    assert coerce_correct(_question(correct=written)) is None


def test_unswaps_correct_and_difficulty_when_the_model_crosses_them():
    q = _question(correct="medium", difficulty="B")
    assert coerce_correct(q) == "B"
    assert q["difficulty"] == "medium"


def test_does_not_unswap_when_only_one_half_looks_crossed():
    # `difficulty` is a real difficulty, so `correct` is just unreadable.
    assert coerce_correct(_question(correct="medium", difficulty="hard")) is None


# ── validate_quizzes ───────────────────────────────────────────────


def test_a_repairable_answer_survives_validation_as_a_plain_label():
    out = validate_quizzes(
        {"quizzes": [_quiz(questions=[_question(correct=c) for c in ("b", "Option C", 3)])]},
        scene_count=4, difficulty="beginner", expected_scenes=[1],
    )
    assert [q["correct"] for q in out[0]["questions"]] == ["B", "C", "D"]


def test_one_broken_checkpoint_no_longer_takes_the_good_ones_with_it():
    broken = _quiz(scene=1, questions=[_question(), _question(correct="medium"), _question()])
    good = _quiz(scene=3)
    out = validate_quizzes(
        {"quizzes": [broken, good]},
        scene_count=4, difficulty="beginner", expected_scenes=[1, 3],
    )
    assert [q["scene"] for q in out] == [3]


def test_a_checkpoint_that_is_not_even_an_object_is_skipped_not_raised():
    out = validate_quizzes(
        {"quizzes": ["nonsense", _quiz(scene=1)]},
        scene_count=4, difficulty="beginner", expected_scenes=[1],
    )
    assert len(out) == 1


def test_a_missing_quizzes_array_is_still_an_error():
    """Structural: nothing was returned at all, which is the model failing rather
    than one checkpoint being malformed — the caller should log that as such."""
    with pytest.raises(ValueError):
        validate_quizzes({}, scene_count=4, difficulty="beginner")


def test_a_checkpoint_on_an_unexpected_scene_is_still_skipped():
    out = validate_quizzes(
        {"quizzes": [_quiz(scene=0), _quiz(scene=1)]},
        scene_count=4, difficulty="beginner", expected_scenes=[1],
    )
    assert [q["scene"] for q in out] == [1]


def test_an_invalid_difficulty_is_filled_from_the_expected_distribution():
    out = validate_quizzes(
        {"quizzes": [_quiz(questions=[_question(difficulty="brutal") for _ in range(3)])]},
        scene_count=4, difficulty="intermediate", expected_scenes=[1],
    )
    assert [q["difficulty"] for q in out[0]["questions"]] == ["easy", "medium", "hard"]
