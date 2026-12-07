"""Lessons and quizzes written by the CALLING model, so the server spends no LLM tokens.

With ``MCP_LESSON_ENGINE=client`` (the default) Sir Jee never calls its own
Groq / Gemini / Claude keys for an MCP request:

1. ``generate_lesson`` returns Sir Jee's lesson brief: the same board-format
   rules, audience guidance and length rules its own generator uses. Nothing is
   generated on the server. A lesson already in the cache is returned instead
   (a database read, no tokens).
2. The client model (Claude, ChatGPT, Gemini...) writes the lesson JSON with its
   own tokens and calls ``submit_lesson``.
3. ``submit_lesson`` checks it with the app's own validators (no LLM), stores it
   for a board link when allowed, and returns the outline. Validation problems
   come back as a clear error the model can fix and resubmit.

``make_quiz`` / ``submit_quiz`` do the same for a stand-alone quiz.

Client-written lessons are stored under their own prompt fingerprint, so a web
learner asking for the same topic is never served one, and they carry
``author: mcp-client`` so the board plays them with the browser's free voice
instead of the paid narration models (see narration_api and BoardPage).
"""

from __future__ import annotations

import asyncio
import copy
import json
import logging
import os
import re
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

from mcp.server.mcpserver.exceptions import ToolError

from backend.learner_levels import (
    AGE_GROUP_GUIDELINES,
    DIFFICULTY_GUIDELINES,
    age_group_for,
    level_for,
)

logger = logging.getLogger(__name__)

CLIENT_AUTHOR = "mcp-client"
LENGTHS = ("micro", "short", "detailed", "max")
LANGUAGES = ("english", "urdu")
MAX_LESSON_BYTES = 200_000
MAX_NOTES = 12
QUIZ_LABELS = ("A", "B", "C", "D")
MIN_QUIZ_QUESTIONS, MAX_QUIZ_QUESTIONS = 3, 10


def lesson_engine() -> str:
    """'client' (default: the calling model writes, zero server tokens) or 'server'."""
    value = os.environ.get("MCP_LESSON_ENGINE", "client").strip().lower()
    if value not in ("client", "server"):
        logger.warning("MCP_LESSON_ENGINE=%r is not client or server; using client", value)
        return "client"
    return value


# ── Request checks shared by both engines ─────────────────────────────


def clean_topic(topic: str) -> str:
    from fastapi import HTTPException

    from backend.security.sanitizer import sanitize_input

    topic = " ".join(str(topic or "").split())
    if not 2 <= len(topic) <= 200:
        raise ToolError("topic must be 2-200 characters")
    try:
        return sanitize_input(topic)
    except HTTPException as exc:
        raise ToolError(str(exc.detail)) from None


def normalize_request(topic: str, age: str, level: str, length: str, language: str) -> dict:
    """Validated request fields, or a ToolError naming the bad one."""
    topic = clean_topic(topic)
    try:
        band = age_group_for(age)
        level = level_for(level)
    except ValueError as exc:
        raise ToolError(str(exc)) from None
    if length not in LENGTHS:
        raise ToolError("length must be one of micro, short, detailed, max")
    language = str(language or "").strip().lower()
    if language not in LANGUAGES:
        raise ToolError("language must be english or urdu")
    return {"topic": topic, "age_group": band, "level": level, "length": length, "language": language}


# ── Cache ─────────────────────────────────────────────────────────────


def client_fingerprint() -> str:
    from backend.lesson_generator import LESSON_FINGERPRINT

    return f"{CLIENT_AUTHOR}:{LESSON_FINGERPRINT}"


def client_key(req: dict, include_quiz: bool) -> str:
    from backend.lesson_cache import lesson_key
    from backend.lesson_generator import LESSON_DSL_VERSION

    return lesson_key(
        topic=req["topic"], age_group=req["age_group"], difficulty=req["level"],
        language=req["language"], length=req["length"], include_quiz=include_quiz,
        dsl_version=LESSON_DSL_VERSION, prompt_fingerprint=client_fingerprint(),
        name_bucket_value="*", web_search=False,
    )


def _server_keys(req: dict, include_quiz: bool) -> list[str]:
    """Keys Sir Jee's own generator stores this request under (shared pool only)."""
    from backend.lesson_cache import lesson_key, name_bucket
    from backend.lesson_generator import LESSON_DSL_VERSION, LESSON_FINGERPRINT
    from backend.mcp_lessons import MCP_LEARNER_NAME

    if name_bucket(MCP_LEARNER_NAME, req["topic"]) != "*":
        return []
    args: dict[str, Any] = {
        "topic": req["topic"], "age_group": req["age_group"], "difficulty": req["level"],
        "language": req["language"], "length": req["length"], "include_quiz": include_quiz,
        "dsl_version": LESSON_DSL_VERSION, "prompt_fingerprint": LESSON_FINGERPRINT, "name_bucket_value": "*",
    }
    return [lesson_key(**args, web_search=False), lesson_key(**args, web_search=True)]


CACHE_LOOKUP_SECONDS = 3.0


async def find_cached(req: dict, include_quiz: bool) -> dict | None:
    """A stored lesson for this request (Sir Jee's own first, then client-written)."""
    return (await find_cached_many([req], include_quiz))[0]


async def find_cached_many(reqs: list[dict], include_quiz: bool) -> list[dict | None]:
    """The stored lesson for each request, in order, from ONE database query.

    Bounded to CACHE_LOOKUP_SECONDS in total: an unreachable database must not
    hold up the brief, so any failure or timeout just means "not cached".
    """
    import asyncio

    from backend.lesson_cache import peek_lessons, personalize

    wanted = [[*_server_keys(req, include_quiz), client_key(req, include_quiz)] for req in reqs]
    try:
        docs = await asyncio.wait_for(peek_lessons([k for keys in wanted for k in keys]),
                                      timeout=CACHE_LOOKUP_SECONDS)
    except Exception:  # noqa: BLE001 - timeout or database error: not cached
        docs = {}
    found: list[dict | None] = []
    for keys in wanted:
        lesson = None
        for key in keys:
            doc = docs.get(key)
            if doc and isinstance(doc.get("lesson"), dict):
                lesson = personalize(doc["lesson"], "")
                lesson.update(lesson_id=key, from_cache=True, _shareable=doc.get("name_bucket") == "*")
                break
        found.append(lesson)
    return found


# ── The brief: what Sir Jee's own generator would be told ─────────────


def _quiz_rules(difficulty: str) -> str:
    from backend.lesson_generator import DIFFICULTY_DISTRIBUTIONS

    dist = ", ".join(DIFFICULTY_DISTRIBUTIONS.get(difficulty, DIFFICULTY_DISTRIBUTIONS["beginner"]))
    return (
        "QUIZ (include_quiz=true): add a top-level \"quizzes\" array to the lesson object.\n"
        "- Checkpoint scenes (0-based) depend on how many scenes you wrote: 1 scene -> [0], "
        "2 -> [1], 3 -> [1, 2], 4 or more -> [1, 3]. One checkpoint per listed scene.\n"
        "- Each checkpoint: {\"scene\": <index>, \"scene_title\": \"...\", \"questions\": [3 questions]}.\n"
        "- Each question: {\"question\": \"...?\", \"options\": [{\"label\": \"A\", \"text\": \"...\"}, "
        "... B, C, D], \"correct\": \"A\"|\"B\"|\"C\"|\"D\", \"difficulty\": \"easy\"|\"medium\"|\"hard\", "
        "\"explanation\": \"one sentence\"}.\n"
        f"- Difficulty of the 3 questions in order: {dist}.\n"
        "- Quizzes are cumulative (scene 0 up to the checkpoint) and test only what the narrations taught. "
        "Question text under 100 characters, option text under 60.\n"
        "- Check every numeric answer (use trace_algorithm when it applies): the marked option must agree "
        "with the explanation."
    )


FIGURES_DIRECTIVE = """\
MOVING FIGURES (you draw them; this is what makes a Sir Jee board come alive):
- Sir Jee's own app draws a MOVING figure for every `figure` whose `glyph` is not stock art, and a
  step-by-step dry run when the lesson works a procedure. Here you draw them, so draw them well.
- For each such figure call draw_figure(topic, subject=<its glyph name>, labels=[its label texts]),
  follow its rules, check your drawing with check_figure (it shows you a picture of it), fix it,
  then add {"for": "<glyph name>", "spec": {...}} to a top-level "figures" list in the lesson.
- No figure in the lesson yet? Add one anyway: draw_figure(topic) without a subject, then
  {"step": n, "spec": {...}} ("step" counts every step of every scene from 0).
- A procedure on values (sorting, searching, trees, graphs, DP, arithmetic, equations, chemistry):
  add {"tool": "<tracer name>", "args": {...}, "step": n}; Sir Jee executes it exactly and tells it
  as its own narrated scene. Tracer names and args: list_trace_tools.
- At most 4 entries. A figure you do not draw still shows the items you wrote.

MOVING PICTURES (counted when you submit):
- The board animates every `figure` (its parts move), every `picture` (each icon moves like its thing:
  a gear turns, a heart beats, a plant sways, a rocket lifts, a flame flickers; linked arrows flow) and
  every `groups` (the crowds breathe). Tables, trees and stacks are boxes of words.
- This lesson needs AT LEAST {floor} of them, spread over different scenes. Draw causes, actors, resources
  and the stages of a story as a `picture` with real icons; draw the thing itself as a `figure`.
- submit_lesson reports `moving_pictures`; below the floor Sir Jee redraws your most picturable
  tree / stack / timeline / flow as a picture (when its labels have icons) and tells you."""


def lesson_brief(req: dict, include_quiz: bool, web_search: bool) -> dict:
    """Everything the calling model needs to write a Sir Jee lesson itself."""
    from backend import lesson_generator as gen

    length_directive = gen.LENGTH_INSTRUCTIONS[req["length"]]
    if req["length"] == "micro":
        # The generator's micro rule lists flow/tree/compare/figure for its one
        # diagram, while the system prompt's PICTURE FLOOR asks for a picture.
        length_directive += (
            "\n- With only one diagram, make it count as the lesson's picture when the topic allows: "
            "a `figure`, or a `picture` / `groups` diagram. Otherwise a flow is fine."
        )
    if not include_quiz:
        length_directive += "\n\n" + gen.TEACH_ONLY_DIRECTIVE
        if req["length"] in ("detailed", "max"):
            length_directive += gen.TEACH_ONLY_DETAILED_EXTRA
    audience = [
        f"Audience: age group {req['age_group']}, level {req['level']}.",
        f"Age group style: {AGE_GROUP_GUIDELINES[req['age_group']]}",
        f"Difficulty style: {DIFFICULTY_GUIDELINES[req['level']]}",
        "Do not address the learner by name (the lesson is shared).",
    ]
    if req["language"] == "urdu":
        audience.append(
            "LANGUAGE: write ALL narration and scene titles in Urdu (Roman Urdu is fine); "
            "keep technical terms in English when there is no Urdu word."
        )
    research = (
        "Research: use your own web search first if you have one, then teach from what you found."
        if web_search else
        "Research: teach from core, widely taught facts about the topic."
    )
    exact = (
        "Exact steps: if the topic involves a procedure Sir Jee can trace (sorting, searching, trees, graphs, "
        "DP, arithmetic, fractions, equations, chemistry), call trace_algorithm and use its numbers, so "
        "every value on the board is right."
    )
    instructions = "\n\n".join([
        gen.ACTIVE_DSL_PROMPT,
        length_directive,
        "\n".join(audience),
        research,
        exact,
        FIGURES_DIRECTIVE.replace("{floor}", str(picture_floor(req["length"]))),
        *([_quiz_rules(req["level"])] if include_quiz else []),
        f"Create a visual whiteboard lesson about: {req['topic']}",
    ])
    submit_args = {
        "topic": req["topic"], "age": req["age_group"], "level": req["level"],
        "length": req["length"], "language": req["language"], "include_quiz": include_quiz,
        "lesson": "<the lesson JSON object: {title, scenes" + (", quizzes" if include_quiz else "") + ", figures}>",
    }
    return {
        "status": "write_lesson",
        "engine": "client",
        "topic": req["topic"],
        "next_step": (
            "Write the lesson JSON yourself following `instructions`, then call submit_lesson with "
            "`submit_args` (put the JSON object in `lesson`). Sir Jee spends no AI credits: you write it."
        ),
        "submit_args": submit_args,
        "instructions": instructions,
    }


def render_brief(brief: dict) -> str:
    args = json.dumps(brief["submit_args"], ensure_ascii=False)
    return (
        f"Sir Jee lesson brief for: {brief['topic']}\n"
        f"NEXT: {brief['next_step']}\n"
        f"submit_lesson arguments: {args}\n\n"
        f"=== INSTRUCTIONS ===\n{brief['instructions']}"
    )


# ── Moving pictures ───────────────────────────────────────────────────


def picture_floor(length: str) -> int:
    from backend.lesson_generator import picture_floor as floor

    return floor(length)


def moving_pictures(result: dict) -> int:
    """Figures, pictures and groups on the validated lesson's board."""
    from backend.lesson_generator import count_pictures

    return count_pictures(result.get("steps") or [])


def picture_notes(result: dict, length: str) -> list[str]:
    """A note for the caller when the lesson is still short of moving pictures."""
    have, want = moving_pictures(result), picture_floor(length)
    if have >= want:
        return []
    note = (
        f"only {have} moving picture(s) (figure / picture / groups); a {length} lesson asks for at least "
        f"{want}. Draw a scene's things as a `picture` with icons (or the object as a `figure`) and "
        "submit again with replace=true."
    )
    return [note]


# ── Accepting a client-written lesson ────────────────────────────────


class _Notes(logging.Handler):
    """Collect the validators' warnings (dropped or repaired blocks) for this thread."""

    def __init__(self) -> None:
        super().__init__(level=logging.INFO)
        self.thread = threading.get_ident()
        self.items: list[str] = []

    def emit(self, record: logging.LogRecord) -> None:
        if record.thread != self.thread or len(self.items) >= MAX_NOTES:
            return
        try:
            message = record.getMessage()
        except Exception:  # noqa: BLE001 - a bad log record is not worth failing for
            return
        # INFO is chatter, except the few changes an author has to hear about.
        if record.levelno < logging.WARNING and not any(k in message for k in _TOLD_INFO):
            return
        plain = _plain_note(message)
        if plain:
            self.items.append(plain[:220])


# INFO records that change what the author sent (the rest of INFO is progress).
_TOLD_INFO = ("backfilled a", "Unknown icon", "short of pictures")

_PLAIN_NOTES: tuple[tuple[re.Pattern, str | None], ...] = (
    # The validator's own words name its classes and stages; an author needs what happened.
    (re.compile(r"Typed diagram kind='(\w+)' failed normalization"),
     ("a {0!r} diagram is missing the fields that kind needs (see the brief), so it was read as a "
      "freeform drawing")),
    (re.compile(r"Dropping diagram block with no drawable items"),
     "a diagram had nothing the board can draw and was left out"),
    (re.compile(r"Diagram degraded to (\d+) salvage bullet"),
     "that diagram could not be drawn, so its text became {0} bullet point(s)"),
    (re.compile(r"Unknown icon '([^']*)' for (?:tile|group) '([^']*)'"),
     ("icon {0!r} for {1!r} is not one Sir Jee has, so it shows the label's first letter (a picture "
      "needs at least 2 real icons)")),
    (re.compile(r"Scene '(.*)' had no diagram . backfilled a (\w+)"),
     ("scene {0!r} had no diagram, so Sir Jee added a {1} of the lesson's titles; give the scene a "
      "diagram of your own to replace it")),
    (re.compile(r"short of pictures . redrew a (\w+) as one"),
     "the lesson was short of pictures, so one of your {0} diagrams was redrawn as a picture"),
    # Counted before the caller's figures are placed; picture_notes reports the final count.
    (re.compile(r"picture\(s\) its length wants"), None),
)


def _plain_note(message: str) -> str | None:
    for pattern, plain in _PLAIN_NOTES:
        found = pattern.search(message)
        if found:
            return plain.format(*found.groups()) if plain else None
    return message.replace("[V2] ", "").replace("[QUIZ] ", "")


@contextmanager
def _collect_notes() -> Iterator[list[str]]:
    handler = _Notes()
    root = logging.getLogger("backend")
    root.addHandler(handler)
    _hear_info(+1)
    try:
        yield handler.items
    finally:
        _hear_info(-1)
        root.removeHandler(handler)


# The validators log a few author-facing changes at INFO (_TOLD_INFO). Where the
# app runs at WARNING those records are never made, so while any submit is being
# checked their loggers are opened to INFO; counted, as submits overlap.
_INFO_LOGGERS = ("backend.models.lesson", "backend.lesson_generator")
_info_lock = threading.Lock()
_info_users = 0
_info_saved: dict[str, int] = {}


def _hear_info(change: int) -> None:
    global _info_users
    with _info_lock:
        _info_users += change
        if change > 0 and _info_users == 1:
            for name in _INFO_LOGGERS:
                log = logging.getLogger(name)
                _info_saved[name] = log.level
                if log.getEffectiveLevel() > logging.INFO:
                    log.setLevel(logging.INFO)
        elif change < 0 and _info_users == 0:
            for name, level in _info_saved.items():
                logging.getLogger(name).setLevel(level)
            _info_saved.clear()


def _as_object(lesson: Any) -> dict:
    """Accept the lesson as an object, or as a JSON string some clients send."""
    if isinstance(lesson, str):
        from backend.lesson_generator import strip_fences

        try:
            lesson = json.loads(strip_fences(lesson))
        except json.JSONDecodeError as exc:
            raise ToolError(f"lesson is not valid JSON: {exc}") from None
    if not isinstance(lesson, dict):
        raise ToolError("lesson must be a JSON object with title and scenes")
    if len(json.dumps(lesson, ensure_ascii=False)) > MAX_LESSON_BYTES:
        raise ToolError(f"lesson is too large (over {MAX_LESSON_BYTES // 1000} kB); write fewer, shorter steps")
    return lesson


def accept_lesson(req: dict, include_quiz: bool, lesson: Any) -> tuple[dict, list[str]]:
    """Validate a client-written lesson exactly like Sir Jee's own; no LLM is called.

    Returns the board-ready lesson and the validator's notes. Raises ToolError
    with the reason when the lesson cannot be shown at all.
    """
    from backend import lesson_generator as gen
    from backend.live_glyph import lead_with_diagrams

    # A copy: the caller's lesson is logged as sent (mcp_submissions), figures and quizzes included.
    data = copy.deepcopy(_as_object(lesson))
    raw_quizzes = data.pop("quizzes", None)
    raw_figures = data.pop("figures", None)
    stand_ins = _stand_in_figures(data, raw_figures)
    sent = copy.deepcopy(data)
    with _collect_notes() as notes:
        try:
            result = gen.validate_lesson(
                data,
                text_budget=gen.SCENE_MAX_TEXT_BLOCKS if include_quiz else gen.SCENE_MAX_TEXT_BLOCKS_TEACH_ONLY,
                diagram_budget=gen.SCENE_MAX_DIAGRAMS_FIDELITY if req["length"] == "max" else gen.SCENE_MAX_DIAGRAMS,
                picture_floor=gen.picture_floor(req["length"]),
            )
        except ValueError as exc:
            raise ToolError(f"lesson rejected: {exc}. Fix it and call submit_lesson again.") from None
        quizzes: list = []
        quiz_notes: list[str] = []
        if include_quiz:
            if not isinstance(raw_quizzes, list) or not raw_quizzes:
                raise ToolError(
                    "include_quiz is true but the lesson has no \"quizzes\" array; add it "
                    "(see the QUIZ rules in the brief) or submit with include_quiz=false"
                )
            quiz_notes = _lesson_quiz_rules(raw_quizzes)
            expected = gen.quiz_scene_indices(result["scene_count"])
            before = len(notes)
            quizzes = gen.validate_quizzes(
                {"quizzes": raw_quizzes}, result["scene_count"], req["level"], expected_scenes=expected,
            )
            if not quizzes:
                why = "; ".join(notes[before:before + 3])
                raise ToolError(
                    f"none of the quiz checkpoints were valid; the lesson has {result['scene_count']} "
                    f"scene(s), so checkpoints go at scenes {expected}, each with exactly 3 questions "
                    "and options labelled A-D" + (f". What failed: {why}" if why else "")
                )
        moved = lead_with_diagrams(result)
        drawn = apply_figures(result, raw_figures, req["topic"], quizzes)
    if moved:
        drawn.append(f"{moved} diagram(s) moved to the first step of their scene, because earlier narration "
                     "already names their parts; check the narration still matches what is on screen")
    drawn += _animate_notes(sent, result)
    result["quizzes"] = quizzes
    result["include_quiz"] = include_quiz
    # "no stock art" is expected here: the caller draws those (or is told it did not).
    kept = [n for n in notes if "Unknown glyph" not in n]
    return result, kept + stand_ins + quiz_notes + _quiet_text_changes(sent, result) + drawn


def _animate_notes(sent: dict, result: dict) -> list[str]:
    """`animate` directives the board dropped, or that have nothing to drive."""
    from backend.models.rigs import RIG_STATES

    stored = {s.get("narration"): s for s in result.get("steps") or []}

    def moves(block: dict) -> bool:
        return block.get("kind") == "figure" and bool(
            block.get("glyph") in RIG_STATES or block.get("motion") or block.get("drawn_states")
            or block.get("glyph_spec"))

    moving_scenes = {s.get("scene") for s in result.get("steps") or []
                     if any(isinstance(b, dict) and moves(b) for b in s.get("blocks") or [])}
    notes: list[str] = []
    n = 0
    for scene in sent.get("scenes") or []:
        for step in (scene.get("steps") if isinstance(scene, dict) else None) or []:
            n += 1
            if not isinstance(step, dict) or step.get("animate") is None:
                continue
            asked = step["animate"]
            kept = stored.get(step.get("narration"))
            if kept is None:
                continue
            state = asked.get("state") if isinstance(asked, dict) else asked
            if "animate" not in kept:
                notes.append(f"step {n}: animate {state!r} names a stage no figure here has, so it was dropped "
                             "(stock rigs list their stages in the brief; your own figure's are motion.states)")
            elif kept.get("scene") not in moving_scenes:
                notes.append(f"step {n}: animate {state!r} is on a step whose scene has no moving figure, so "
                             "it does nothing")
    return notes[:6]


def _lesson_quiz_rules(raw_quizzes: list) -> list[str]:
    """The submit_quiz rules for a lesson's checkpoints: the same quiz card shows both.

    Raises ToolError for what the card cannot show well (overlong text, a repeat in one checkpoint);
    returns notes for what it can (a missing explanation).
    """
    errors: list[str] = []
    notes: list[str] = []
    for k, checkpoint in enumerate(raw_quizzes, 1):
        questions = checkpoint.get("questions") if isinstance(checkpoint, dict) else None
        if not isinstance(questions, list) or not questions:
            continue                     # validate_quizzes reports the missing questions
        try:
            _items, problems = accept_quiz(questions)
        except ToolError as exc:
            errors.append(f"checkpoint {k}: {exc}")
            continue
        for problem in problems:
            (notes if "kept, but" in problem else errors).append(f"checkpoint {k} {problem}")
        for n, q in enumerate(questions, 1):
            level = q.get("difficulty") if isinstance(q, dict) else None
            if level is not None and level not in ("easy", "medium", "hard"):
                notes.append(f"checkpoint {k} Q{n}: difficulty {level!r} is not easy, medium or hard, "
                             "so the expected one was used")
    if errors:
        raise ToolError("quiz rules not met (the same as submit_quiz): " + "; ".join(errors[:6])
                        + ". Fix them and call submit_lesson again.")
    return notes


def _quiet_text_changes(sent: dict, result: dict) -> list[str]:
    """Text the validator shortened or retyped without logging it.

    Counted as repairs like any other note, so a later submit that fits the
    limits is recognised as the cleaner one.
    """
    from backend.models.lesson import TEXT_BLOCK_KINDS, TEXT_LIMITS

    stored = [" ".join(str(b.get("text", "")).split()) for s in result.get("steps") or []
              for b in s.get("blocks") or [] if isinstance(b, dict) and b.get("block") in TEXT_BLOCK_KINDS]
    notes: list[str] = []
    retyped: list[str] = []
    for block in _blocks_of(sent):
        kind = block.get("block") or block.get("type")
        if kind not in (*TEXT_BLOCK_KINDS, "diagram"):
            if isinstance(block.get("text") or block.get("content"), str) and kind not in retyped:
                retyped.append(str(kind))
            continue
        if kind not in TEXT_LIMITS or not isinstance(block.get("text"), str):
            continue
        text = " ".join(block["text"].split())
        limit = TEXT_LIMITS[kind]
        if len(text) > limit and text not in stored:
            notes.append(f"{kind} {text[:40]!r}... is {len(text)} characters and was cut to {limit}")
    from backend.models.lesson import _normalize_kind

    for block in _blocks_of(sent):
        if (block.get("block") or block.get("type")) != "diagram":
            continue
        kind = block.get("kind")
        if isinstance(kind, str) and kind.strip() and _normalize_kind(kind) is None:
            notes.append(f"diagram kind {kind!r} is not one the board draws, so it was guessed from the "
                         "block's fields; name a real kind (flow, compare, figure, axes, ...)")
        columns = block.get("columns") if isinstance(block.get("columns"), list) else []
        if _normalize_kind(kind) == "compare" and columns:
            rows = max((len(c.get("rows") or []) for c in columns if isinstance(c, dict)), default=0)
            name = repr(block["caption"]) if block.get("caption") else "(no caption)"
            if len(columns) > 3:
                notes.append(f"compare table {name}: {len(columns)} columns sent, the board shows 3; "
                             "the extra columns were dropped")
            if rows > 4:
                notes.append(f"compare table {name}: a column has {rows} rows, the board shows 4; "
                             "rows after the 4th were dropped")
        if _normalize_kind(kind) == "figure" and not block.get("glyph"):
            for label in block.get("labels") or []:
                if isinstance(label, dict) and label.get("part") and "x" not in label and not block.get("glyph_wanted"):
                    notes.append(f"figure {block.get('caption')!r}: label {label.get('text')!r} names part "
                                 f"{label['part']!r}, but the figure has no stock art to find it on; give the "
                                 "label x and y")
    if retyped:
        notes.append(f"block type(s) {', '.join(repr(k) for k in retyped[:4])} are not heading, para, bullet or "
                     "diagram, so they were shown as paragraphs")
    return notes[:8]


def _blocks_of(data: dict):
    """Every block of a client lesson, written as scenes[].steps[] or as flat steps[]."""
    steps = [s for scene in data.get("scenes") or [] if isinstance(scene, dict)
             for s in scene.get("steps") or []]
    steps += list(data.get("steps") or []) if isinstance(data.get("steps"), list) else []
    for step in steps:
        if isinstance(step, dict) and isinstance(step.get("blocks"), list):
            yield from (b for b in step["blocks"] if isinstance(b, dict))


def _drawn_states(spec: dict) -> list:
    """A drawing's stages, as motion.states (or the top-level "states" some authors write)."""
    motion = spec.get("motion")
    for states in (motion.get("states") if isinstance(motion, dict) else None, spec.get("states")):
        if isinstance(states, list) and states:
            return states
    return []


def _stand_in_figures(data: dict, figures: Any) -> list[str]:
    """Give a figure block that names the caller's own drawing a stand-in to validate with.

    A block like {"kind": "figure", "glyph": "double_circulation"} names no
    stock art and carries no items: the drawing is in `figures` under the same
    name. The board's validator would turn such a block into bullet points
    before the drawing could reach it, so it gets a framed stand-in (and its
    labels the drawing's anchors) first; apply_figures then puts the drawing on
    it. A block that names neither stock art nor a drawing is refused with the
    fix, instead of quietly becoming bullet points.
    """
    from backend.models.glyphs import canonical_glyph
    from backend.models.rigs import clean_part_name

    drawn: dict[str, dict] = {}
    for entry in figures if isinstance(figures, list) else []:
        if isinstance(entry, dict) and isinstance(entry.get("spec"), dict):
            spec = entry["spec"]
            motion = spec.get("motion")
            if isinstance(motion, dict) and not motion.get("states") and isinstance(spec.get("states"), list):
                # The board reads stages from motion.states only.
                motion["states"] = [s if isinstance(s, dict) else {"name": s} for s in spec.pop("states")]
            key = clean_part_name(_clean_subject(entry.get("for")))
            if key:
                drawn[key] = entry["spec"]
    notes: list[str] = []
    missing: list[str] = []
    for block in _blocks_of(data):
        if block.get("block") != "diagram" or block.get("kind") != "figure":
            continue
        name = block.get("glyph") or block.get("glyph_wanted") or block.get("caption")
        key = clean_part_name(name) if name else None
        spec = drawn.get(key) if key else None
        if spec is not None:
            # A step's "animate" names this drawing's stages ("filling"); the
            # drawing joins the lesson only after validation, so without this
            # its stages were unknown there and got swapped for a stock rig's
            # ("diastole") or dropped.
            states = _drawn_states(spec)
            if states:
                block["drawn_states"] = states
        name = block.get("glyph")
        if not name or canonical_glyph(name) is not None:
            continue
        if isinstance(block.get("items"), list) and block["items"]:
            continue
        key = clean_part_name(name)
        spec = drawn.get(key) if key else None
        if spec is None:
            missing.append(str(name))
            continue
        width = spec.get("width") if isinstance(spec.get("width"), (int, float)) else 400
        height = spec.get("height") if isinstance(spec.get("height"), (int, float)) else 300
        block.setdefault("width", width)
        block.setdefault("height", height)
        block["items"] = [{"type": "rect", "x": 4, "y": 4, "w": width - 8, "h": height - 8, "stroke": "structure"}]
        # glyph_wanted is how apply_figures finds this block. Not "glyph": that
        # asks the stock library, which logs a miss and queues the name to be drawn.
        block.pop("glyph", None)
        block["glyph_wanted"] = key
        anchors = spec.get("anchors") if isinstance(spec.get("anchors"), dict) else {}
        for label in block.get("labels") or []:
            if isinstance(label, dict) and "x" not in label:
                point = anchors.get(clean_part_name(label.get("part") or label.get("text")) or "")
                if isinstance(point, list) and len(point) == 2:
                    label["x"], label["y"] = point
                else:
                    notes.append(f"figure {name!r}: label {label.get('text')!r} names part "
                                 f"{label.get('part') or label.get('text')!r}, which your drawing has no anchor "
                                 f"for, so it was put in the middle; use one of: {', '.join(sorted(anchors)[:8])}")
    if missing:
        names = ", ".join(repr(n) for n in dict.fromkeys(missing))
        raise ToolError(
            f"figure block(s) {names} name no stock glyph and no drawing of yours: draw each with "
            "draw_figure and add it to \"figures\" as {\"for\": <the same name>, \"spec\": {...}}, give the "
            "block its own \"items\", or use a stock glyph named in the brief. Nothing was stored."
        )
    return notes


async def stored_repairs(req: dict, include_quiz: bool) -> int | None:
    """How many repairs the stored client lesson for these settings needed.

    None when nothing is stored (or the store cannot say). A lesson stored
    before repairs were counted reads as 0, so it is never displaced unasked.
    """
    from backend.lesson_cache import peek_lesson

    try:
        doc = await asyncio.wait_for(peek_lesson(client_key(req, include_quiz)), timeout=CACHE_LOOKUP_SECONDS)
    except Exception:  # noqa: BLE001 - an unreachable store is reported when storing
        return None
    if not (doc and doc.get("lesson")):
        return None
    repairs = doc.get("repairs")
    return repairs if isinstance(repairs, int) and not isinstance(repairs, bool) else 0


async def already_stored(req: dict, include_quiz: bool) -> bool:
    """Is a client lesson for these settings stored already? False when unsure."""
    return await stored_repairs(req, include_quiz) is not None


async def store_lesson(req: dict, include_quiz: bool, result: dict, repairs: int = 0) -> str:
    """Store a validated client lesson for board links; returns its id."""
    from backend.lesson_cache import normalize_topic, put_lesson
    from backend.lesson_generator import LESSON_DSL_VERSION

    key = client_key(req, include_quiz)
    await put_lesson(key, result, {
        "topic": req["topic"], "topic_normalized": normalize_topic(req["topic"]),
        "age_group": req["age_group"], "difficulty": req["level"], "language": req["language"],
        "length": req["length"], "include_quiz": include_quiz, "name_bucket": "*",
        "prompt_fingerprint": client_fingerprint(), "dsl_version": LESSON_DSL_VERSION,
        "author": CLIENT_AUTHOR,
        # What the validator had to fix: a later submit that needs fewer
        # repairs replaces this one without replace=true.
        "repairs": int(repairs),
    })
    return key


# ── Stand-alone quiz ─────────────────────────────────────────────────


def quiz_brief(topic: str, age_group: str, level: str, language: str, count: int) -> dict:
    from backend.lesson_generator import DIFFICULTY_DISTRIBUTIONS

    dist = DIFFICULTY_DISTRIBUTIONS.get(level, DIFFICULTY_DISTRIBUTIONS["beginner"])
    instructions = "\n".join([
        f"Write {count} multiple-choice questions about: {topic}",
        f"Audience: age group {age_group}, level {level}. {AGE_GROUP_GUIDELINES[age_group]}",
        f"Difficulty mix (repeat in order): {', '.join(dist)}.",
        *(["Write the questions, options and explanations in Urdu (Roman Urdu is fine)."]
          if language == "urdu" else []),
        ("Each question: {\"question\": \"...?\", \"options\": {\"A\": \"...\", \"B\": \"...\", \"C\": \"...\", "
         "\"D\": \"...\"}, \"answer\": \"A\"|\"B\"|\"C\"|\"D\", \"explanation\": \"one sentence\"}."),
        "Exactly one option is right; distractors are plausible but clearly wrong to someone who understood.",
        "Question text under 100 characters, options under 60.",
        ("Check every numeric answer (call trace_algorithm when the question is about a procedure it can "
         "trace): the marked answer must agree with the explanation."),
    ])
    return {
        "status": "write_quiz",
        "engine": "client",
        "topic": topic,
        "next_step": "Write the questions yourself, then call submit_quiz with topic and questions. "
                     "Sir Jee spends no AI credits: you write it.",
        "instructions": instructions,
    }


QUIZ_QUESTION_MAX = 100
QUIZ_OPTION_MAX = 60
QUIZ_EXPLANATION_MAX = 200     # "one sentence"


def accept_quiz(questions: Any) -> tuple[list[dict], list[str]]:
    """Normalise client-written questions; returns (valid items, problems)."""
    from backend.lesson_generator import coerce_correct

    if isinstance(questions, str):
        try:
            questions = json.loads(questions)
        except json.JSONDecodeError as exc:
            raise ToolError(f"questions is not valid JSON: {exc}") from None
    if isinstance(questions, dict) and isinstance(questions.get("questions"), list):
        questions = questions["questions"]
    if not isinstance(questions, list) or not questions:
        raise ToolError("questions must be a non-empty list")
    if len(questions) > MAX_QUIZ_QUESTIONS:
        raise ToolError(f"at most {MAX_QUIZ_QUESTIONS} questions")
    items: list[dict] = []
    problems: list[str] = []
    asked: set[str] = set()
    for n, q in enumerate(questions, 1):
        if not isinstance(q, dict) or not isinstance(q.get("question"), str) or not q["question"].strip():
            problems.append(f"Q{n}: needs a 'question' string")
            continue
        text = " ".join(q["question"].split())
        # The limits the brief states: past them the board's quiz card overflows.
        if len(text) > QUIZ_QUESTION_MAX:
            problems.append(f"Q{n}: the question is {len(text)} characters; keep it under {QUIZ_QUESTION_MAX}")
            continue
        if text.casefold() in asked:
            problems.append(f"Q{n}: the same question is asked twice")
            continue
        options = q.get("options")
        if isinstance(options, list) and len(options) == 4:
            if all(isinstance(o, dict) for o in options):
                options = {o.get("label"): o.get("text") for o in options}
            elif all(isinstance(o, str) for o in options):
                options = dict(zip(QUIZ_LABELS, options))
        if (not isinstance(options, dict) or set(options) != set(QUIZ_LABELS)
                or any(not isinstance(v, str) or not v.strip() for v in options.values())):
            problems.append(f"Q{n}: needs 4 non-empty options labelled A, B, C, D")
            continue
        if len({" ".join(v.split()).casefold() for v in options.values()}) < 4:
            problems.append(f"Q{n}: two options are the same")
            continue
        long = [k for k, v in options.items() if len(" ".join(v.split())) > QUIZ_OPTION_MAX]
        if long:
            problems.append(f"Q{n}: option {', '.join(sorted(long))} is over {QUIZ_OPTION_MAX} characters")
            continue
        raw = q.get("answer", q.get("correct"))
        answer = coerce_correct({
            "correct": raw,
            "options": [{"label": k, "text": v} for k, v in options.items()],
            "difficulty": q.get("difficulty"),
        })
        if answer is None:
            problems.append(f"Q{n}: answer must be one of A, B, C, D (got {raw!r})")
            continue
        explanation = q.get("explanation") if isinstance(q.get("explanation"), str) else ""
        if len(" ".join(explanation.split())) > QUIZ_EXPLANATION_MAX:
            problems.append(f"Q{n}: the explanation is over {QUIZ_EXPLANATION_MAX} characters; keep it to one sentence")
            continue
        if not explanation.strip():
            # Still a usable question; the learner is just not told why.
            problems.append(f"Q{n}: kept, but has no 'explanation', so learners are not told why the answer "
                            "is right; add one sentence")
        asked.add(text.casefold())
        items.append({
            "question": text,
            "options": {k: options[k] for k in QUIZ_LABELS},
            "answer": answer,
            "explanation": explanation.strip(),
        })
    return items, problems


# ── Figures drawn by the CALLING model ───────────────────────────────
#
# Sir Jee's own generator asks its LLM keys for a moving figure (backend/live_glyph)
# whenever a lesson's figure is not stock art, and for a dry run when the lesson
# works through a procedure. On the client engine the caller draws them instead:
# draw_figure hands it the same drawing rules, check_figure shows it a rendering
# of its own drawing to mark (the review Sir Jee's model gets), and submit_lesson
# takes the finished specs in the lesson's "figures" list. Only code runs here:
# the shape and trace checkers, the Pillow proof renderer, and the library and
# tracer programs that compute a dry run exactly.

MAX_FIGURES = 4
FIGURE_KINDS = ("auto", "figure", "trace")
_FIGURE_ENTRY_KEYS = ("spec", "tool", "library")


def _clean_subject(subject: str | None) -> str | None:
    text = " ".join(str(subject or "").split())[:80]
    # A name copied from a checked spec ("live_lever") means the same subject.
    text = text.removeprefix("live_").removeprefix("live ")
    return text or None


def _stock_glyph(subject: str | None, topic: str) -> str | None:
    """Sir Jee's own stock glyph for this subject (or, with no subject, the topic)."""
    from backend.lesson_generator import GLYPH_NAMES, _scene_glyph
    from backend.models.rigs import clean_part_name

    if subject:
        key = clean_part_name(subject)
        if key in GLYPH_NAMES:
            return key
        found = _scene_glyph([subject])
        if found or re.search(r"[A-Za-z]", subject):
            return found
        # A subject in Urdu (or any non-Latin script) cannot match the English
        # glyph names, so the topic decides, as when no subject is given.
    return _scene_glyph([topic])


def _trace_tool_menu() -> str:
    from backend import trace_tools

    return "\n".join(f"  {t.name}: {t.args}  ({t.does})" for t in trace_tools.TOOLS)


def _is_trace(raw: dict) -> bool:
    if raw.get("kind") == "trace":
        return True
    return isinstance(raw.get("steps"), list) and isinstance(raw.get("items"), list) and "shapes" not in raw


def _spec_object(value: Any, where: str) -> dict:
    if isinstance(value, str):
        from backend.lesson_generator import strip_fences

        try:
            value = json.loads(strip_fences(value))
        except json.JSONDecodeError as exc:
            raise ToolError(f"{where} is not valid JSON: {exc}") from None
    if not isinstance(value, dict):
        raise ToolError(f"{where} must be a JSON object")
    if len(json.dumps(value, ensure_ascii=False)) > MAX_LESSON_BYTES // 2:
        raise ToolError(f"{where} is too large; use fewer shapes or steps")
    return copy.deepcopy(value)


def figure_brief(topic: str, subject: str | None, labels: list[str] | None, kind: str) -> dict:
    """The drawing rules for one figure or dry run, for the caller to follow."""
    from backend import live_glyph, live_trace, trace_library, trace_skills

    topic = clean_topic(topic)
    subject = _clean_subject(subject)
    if kind not in FIGURE_KINDS:
        raise ToolError(f"kind must be one of {', '.join(FIGURE_KINDS)}")
    names = [" ".join(str(x).split())[:40] for x in (labels or [])[:12] if str(x).strip()]
    base = {"topic": topic, "subject": subject}
    stock = _stock_glyph(subject, topic) if kind != "trace" else None
    if stock:
        return {**base, "status": "stock", "kind": "figure", "glyph": stock, "figure_entry": None,
                "next_step": (
                    f'Sir Jee already has reviewed MOVING art for this: use {{"glyph": "{stock}"}} in your '
                    'figure block, with labels as {"text", "part"} (see the brief). No drawing and no '
                    '"figures" entry needed: stock art is better than a fresh drawing.'),
                "instructions": ""}
    for asked in (subject, topic):
        if asked and kind != "figure" and trace_library.match(asked) is not None:
            entry = {"library": asked, "step": "<index of the lesson step it follows>"}
            return {**base, "status": "computed", "kind": "trace", "figure_entry": entry,
                    "next_step": (
                        "Sir Jee computes this dry run itself, exactly (no drawing needed). Add "
                        f"{json.dumps(entry)} to the lesson's \"figures\" list. Also fine: a "
                        "{\"tool\": ..., \"args\": ...} entry with your own example values."),
                    "instructions": ""}
    if kind == "auto":
        kind = "trace" if live_trace.wants_trace(subject, topic) else "figure"
    for_key = {"for": subject} if subject else {"step": "<index of the lesson step it belongs to>"}
    if kind == "trace":
        skill = trace_skills.guess(subject, topic)
        prompt = live_trace.trace_prompt(subject, topic, skill=skill.card if skill else "")
        extra = (
            "\n\nBEFORE YOU HAND-WRITE A RUN: if one of Sir Jee's tracers below fits, do not write the run. "
            "Put {\"tool\": name, \"args\": {...}, \"step\": n} in the lesson's \"figures\" list instead: "
            "Sir Jee executes the procedure, so every value is exact.\n" + _trace_tool_menu()
        )
    else:
        prompt = live_glyph._prompt(subject, topic, names)
        extra = ""
    entry = {**for_key, "spec": "<the JSON object you drew>"}
    notes = (
        "\n\nFOR YOU, THE CALLING MODEL (not part of the drawing rules):\n"
        "- If the rules tell you to output {\"switch\": \"trace\"} or {\"switch\": \"figure\"}, call "
        "draw_figure again with that kind instead.\n"
        "- Call check_figure with your spec: it runs the board's checks and, for a figure, returns a "
        "picture of your drawing (anchors named, travel paths in red). Mark it as a strict examiner "
        "and fix what is wrong; one or two rounds is usually enough.\n"
        f"- Then add {json.dumps(entry)} to the lesson's \"figures\" list and submit the lesson.\n"
        "- \"step\" counts every step of every scene from 0, in order."
    )
    return {**base, "status": "draw_figure", "kind": kind, "figure_entry": entry,
            "next_step": "Draw it following `instructions`, check it with check_figure, then put it in the "
                         "lesson's \"figures\" list.",
            "instructions": prompt + extra + notes}


def check_figure(spec: Any, subject: str | None = None) -> dict:
    """Run the board's own checks on a drawn spec. No LLM.

    Returns {"usable", "kind", "rank", "problems", "replay"?, "png"?}; rank 2 means
    a clean moving figure (or run), lower means still, thin or crowded.
    """
    from backend import live_glyph, live_trace
    from backend.live_render import render_png

    raw = _spec_object(spec, "spec")
    subject = _clean_subject(subject)
    if _is_trace(raw):
        clean, problems = live_trace.check_trace_spec(raw)
        out: dict = {"kind": "trace", "usable": clean is not None, "problems": problems[:12]}
        if clean is not None:
            out["rank"] = float(clean.get("_rank", 2.0))
            out["steps"] = len(clean["steps"])
            out["replay"] = live_trace.as_text(clean)
        return out
    clean, problems = live_glyph.check_live_spec(raw, subject)
    if clean is not None:
        problems = [*problems, *_quiet_changes(raw, clean)]
    out = {"kind": "figure", "usable": clean is not None, "problems": problems[:12]}
    if clean is not None:
        out["rank"] = live_glyph._rank(clean)
        out["moves"] = "motion" in clean
        out["shapes"] = len(clean["shapes"])
        out["parts"] = sorted(clean["anchors"])
        png = render_png(clean, clean.get("_names") or {})
        if png:
            out["png"] = png
    return out


def _quiet_changes(raw: dict, clean: dict) -> list[str]:
    """What the board's cleaner changed without saying so, told to the author.

    The cleaner crops a drawing to its content and drops motions and anchors it
    cannot use; for Sir Jee's own pipeline that is the right repair, but an
    author checking a drawing has to hear about it to fix it.
    """
    from backend.models.rigs import clean_part_name

    notes: list[str] = []
    width, height = raw.get("width"), raw.get("height")
    if not (isinstance(width, (int, float)) and 220 <= width <= 560
            and isinstance(height, (int, float)) and 180 <= height <= 400):
        notes.append(f"canvas {width}x{height} is outside width 220-560, height 180-400; the board cropped it "
                     "to the drawing's own size")
    anchors = raw.get("anchors") if isinstance(raw.get("anchors"), dict) else {}
    kept_anchors = clean.get("anchors") or {}
    lost = [str(k) for k in anchors if clean_part_name(k) not in kept_anchors]
    if lost:
        notes.append(f"anchors {', '.join(lost[:6])} were dropped: each needs [x, y] numbers inside the canvas")
    motion = raw.get("motion") if isinstance(raw.get("motion"), dict) else {}
    kept = {(m.get("part"), m.get("type")) for m in (clean.get("motion") or {}).get("motions") or []}
    for m in motion.get("motions") or []:
        if isinstance(m, dict) and (clean_part_name(m.get("part")), m.get("type")) not in kept:
            notes.append(f"motion {m.get('type')!r} on part {m.get('part')!r} was dropped: no shape is tagged "
                         "with that part, or the motion is malformed")
    labels = raw.get("labels") if isinstance(raw.get("labels"), dict) else {}
    missing = [f"{text!r} -> {anchor!r}" for text, anchor in labels.items()
               if clean_part_name(anchor) not in kept_anchors]
    if missing:
        notes.append(f"labels {', '.join(missing[:4])} point at no anchor, so they are not shown; "
                     f"anchors are: {', '.join(sorted(kept_anchors)[:8])}")
    notes += _motion_off_canvas(motion, anchors, width, height)
    period = motion.get("period")
    if isinstance(period, (int, float)) and not isinstance(period, bool) and not 2 <= period <= 8:
        notes.append(f"motion period {period} s is outside 2-8 s; the board clamps it to 1.5-12 s")
    defined = {clean_part_name(s.get("name") if isinstance(s, dict) else s)
               for s in motion.get("states") or []} - {None}
    for m in motion.get("motions") or []:
        if isinstance(m, dict) and isinstance(m.get("states"), list):
            unknown = [str(s) for s in m["states"] if clean_part_name(s) not in defined]
            if unknown:
                notes.append(f"motion on {m.get('part')!r} names stage(s) {', '.join(unknown[:4])} that "
                             f"motion.states does not define ({', '.join(sorted(defined)) or 'none'}), so they "
                             "were dropped")
    return notes


def _motion_off_canvas(motion: dict, anchors: dict, width: object, height: object) -> list[str]:
    """Slides and travel paths that carry a part off the drawing."""
    from backend.models.rigs import clean_part_name

    if not (isinstance(width, (int, float)) and isinstance(height, (int, float))):
        return []

    def outside(x: object, y: object) -> bool:
        return (isinstance(x, (int, float)) and isinstance(y, (int, float))
                and not (-2 <= x <= width + 2 and -2 <= y <= height + 2))

    notes: list[str] = []
    for m in motion.get("motions") or []:
        if not isinstance(m, dict):
            continue
        part = m.get("part")
        by = m.get("by")
        at = anchors.get(part) or anchors.get(clean_part_name(part) or "")
        if m.get("type") == "slide" and isinstance(by, list) and len(by) == 2:
            x, y = (at if isinstance(at, list) and len(at) == 2 else (width / 2, height / 2))
            if all(isinstance(v, (int, float)) for v in (x, y, *by)) and outside(x + by[0], y + by[1]):
                notes.append(f"slide on {part!r} by {by} carries it off the {width}x{height} canvas")
        path = m.get("path")
        if isinstance(path, list) and any(isinstance(p, list) and len(p) == 2 and outside(*p) for p in path):
            notes.append(f"{m.get('type')} path of {part!r} leaves the {width}x{height} canvas")
    return notes


def _wanted_block(blocks: list[dict], name: str | None) -> dict | None:
    from backend.models.rigs import clean_part_name

    key = clean_part_name(name) if name else None
    if not key:
        return None
    for block in blocks:
        if key in (clean_part_name(block.get("glyph_wanted")), clean_part_name(block.get("caption"))):
            return block
    return None


def _stock_block(steps: list[dict], name: str) -> bool:
    from backend.models.rigs import clean_part_name

    key = clean_part_name(name)
    return bool(key) and any(
        isinstance(b, dict) and b.get("block") == "diagram" and b.get("glyph") == key
        for step in steps for b in step.get("blocks") or [])


def _checked_run(raw: dict | None, where: str) -> dict:
    from backend import live_trace

    spec, problems = live_trace.check_trace_spec(raw)
    if spec is None or any("on top of each other" in p for p in problems):
        raise ToolError(f"{where}: the run failed the board's checks: {'; '.join(problems[:4]) or 'unusable'}")
    spec["_rank"] = 2.0
    return spec


def _scene_map(steps: list[dict]) -> dict[int, int]:
    return {id(step): int(step.get("scene") or 0) for step in steps}


def apply_figures(result: dict, figures: Any, topic: str, quizzes: list[dict]) -> list[str]:
    """Put the caller's figures and dry runs on a validated lesson. No LLM.

    Each entry is {"for": glyph name | "step": n, plus one of "spec" (a drawn
    figure or a hand-written run), "tool"+"args" (a tracer run) or "library"
    (a run Sir Jee's library computes)}. With no entries the free extras still
    run: the library's exact dry run for the topic and its stock figure.
    Quiz checkpoints follow their scene when a run scene is inserted.
    Returns notes for the caller; raises ToolError on an unusable entry.
    """
    from backend import live_glyph as lg
    from backend import live_trace, trace_library, trace_tools

    if figures is None:
        entries: list = []
    elif isinstance(figures, list):
        entries = figures
    else:
        raise ToolError('"figures" must be a list of entries like {"for": "heart", "spec": {...}}')
    if len(entries) > MAX_FIGURES:
        raise ToolError(f"at most {MAX_FIGURES} figures per lesson")
    notes: list[str] = []
    steps = result.get("steps") or []
    wanting = lg._wanting(result)
    runs: list[tuple[dict, int]] = []          # (spec, entry index)
    told: list[tuple[dict, int, int]] = []     # (block, home scene, entry index)
    placed: set[str] = set()
    for i, entry in enumerate(entries):
        where = f"figures[{i}]"
        if not isinstance(entry, dict) or not any(k in entry for k in _FIGURE_ENTRY_KEYS):
            raise ToolError(f'{where} needs one of "spec", "tool" (+"args") or "library"')
        step = entry.get("step")
        if step is not None and not (isinstance(step, int) and not isinstance(step, bool) and 0 <= step < len(steps)):
            raise ToolError(f"{where}: step {step!r} is not a step of this lesson; use 0 to {len(steps) - 1} "
                            "(steps are counted across the whole lesson, from 0)")
        target = _clean_subject(entry.get("for"))
        if "tool" in entry:
            tool = str(entry.get("tool") or "").strip().lower()
            try:
                raw = trace_tools.call(tool, lg._for_lesson(tool, entry.get("args"), steps))
            except trace_tools.ToolError as exc:
                raise ToolError(f"{where}: tracer {tool!r} refused: {exc}") from None
            spec = _checked_run(raw, where)
        elif "library" in entry:
            raw = trace_library.match(str(entry.get("library") or "")[:300])
            if raw is None:
                raise ToolError(f"{where}: Sir Jee has no computed run for {entry.get('library')!r}; "
                                "use a tracer (\"tool\") or draw it with draw_figure")
            spec = _checked_run(raw, where)
        else:
            raw = _spec_object(entry.get("spec"), f"{where}.spec")
            if _is_trace(raw):
                spec, problems = live_trace.check_trace_spec(raw)
            else:
                spec, problems = lg.check_live_spec(raw, target)
            if spec is None:
                raise ToolError(f"{where} rejected by the board's checks: {'; '.join(problems[:6])}. "
                                "Fix it (check_figure shows the problems) and submit again.")
            notes += [f"{where}: {p}" for p in problems[:3]]
            if spec.get("kind") != "trace":
                notes += [f"{where}: {p}" for p in _quiet_changes(raw, spec)[:3]]
        if step is not None:
            spec["_step"] = step
        if target and spec.get("kind") != "trace" and _stock_block(steps, target):
            notes.append(f"{where}: {target!r} is Sir Jee's stock art, which already moves; your drawing was not "
                         "needed and was left out")
            continue
        block = _wanted_block(wanting, target)
        if spec.get("kind") == "trace":
            if block is not None:
                # The lesson asked for this object; a procedure is told as its own scene.
                wanting.remove(block)
                lg._apply(block, spec)
                home = lg._detach(result, block)
                if home is not None:
                    told.append((block, home, i))
                    continue
            runs.append((spec, i))
            continue
        if block is not None:
            wanting.remove(block)
            lg._apply(block, spec)
            placed.add(target)
            continue
        if "motion" not in spec:
            raise ToolError(f"{where}: a figure placed on its own must move; tag moving shapes with "
                            '"part" and add "motion" (check_figure shows what is missing)')
        slot = lg._slot(result, spec.get("_step"))
        if slot is None:
            if target and target in placed:
                why = f"a figure for {target!r} was already placed"
            elif target:
                why = f"no figure block names {target!r}, and every scene already has its diagrams"
            else:
                why = "it names no block (\"for\") and every scene already has its diagrams"
            notes.append(f"{where}: {why}; the figure was left out")
            continue
        index, replace = slot
        new = lg._auto_block(spec)
        blocks = steps[index].setdefault("blocks", [])
        if replace is None:
            blocks.append(new)
        else:
            blocks[replace] = new
        if target:
            notes.append(f"{where}: no figure block names {target!r}; placed at step {index}")

    # Free, exact extras: what Sir Jee's own lessons get without any model call.
    if not entries and not lg._has_figure(result) and lg._stock_figure(result, topic):
        notes.append("Sir Jee added its stock moving figure for this topic")
    if not runs and not told:
        library = lg._library_run(result, topic)
        if library is not None:
            runs.append((library, len(entries)))
            notes.append("Sir Jee added its computed dry run for this topic as a narrated scene")

    # Every run's home scene is fixed against the lesson AS WRITTEN, then the
    # runs go in from the last scene back, so inserting one never shifts the
    # home of another (and "step" keeps meaning the caller's own step).
    pending = [(home, seq, block) for block, home, seq in told]
    for spec, seq in runs:
        home = lg._home_scene(result, spec, spec.get("_step"))
        pending.append((home, seq, lg._auto_block(spec)))
    before = _scene_map(steps)
    for home, _seq, block in sorted(pending, key=lambda p: (-p[0], -p[1])):
        lg._tell(result, block, home)
    if pending:
        after = _scene_map(result["steps"])
        moved = {old: after[key] for key, old in before.items()}
        for quiz in quizzes:
            if quiz.get("scene") in moved:
                quiz["scene"] = moved[quiz["scene"]]
    for block in wanting:
        notes.append(f"figure {block.get('glyph_wanted') or block.get('caption')!r} has no drawing, so it shows "
                     "your items; draw_figure gives it a moving figure")
    return notes
