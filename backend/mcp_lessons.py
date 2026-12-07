"""MCP lesson and quiz tools.

Two engines (MCP_LESSON_ENGINE, see backend/mcp_authoring.py):

- client (default): the CALLING model writes the lesson / quiz from Sir Jee's
  brief and submits it; the server never spends its own LLM tokens.
- server: Sir Jee's own generator runs on the app's keys (cheap defaults, lesson
  cache, token required over HTTP, shared call budget).
"""

from __future__ import annotations

import asyncio
import logging
import os
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from typing import Any, Literal
from urllib.parse import quote
from weakref import WeakKeyDictionary

import anyio
from mcp import types
from mcp.server.mcpserver import Context, MCPServer
from mcp.server.mcpserver.exceptions import ToolError

from backend import mcp_submissions as submissions
from backend.mcp_access import caller_from, check_rate, require_lesson_access

logger = logging.getLogger(__name__)

LESSON_TIMEOUT_SECONDS = 240.0
MAX_CONCURRENT_LESSONS = 1
LESSON_SLOT_WAIT_SECONDS = 5.0
_SLOTS: WeakKeyDictionary[asyncio.AbstractEventLoop, asyncio.Semaphore] = WeakKeyDictionary()
_LABELS = ("A", "B", "C", "D")
_ANNOTATIONS = types.ToolAnnotations(
    readOnlyHint=False, destructiveHint=False, idempotentHint=True, openWorldHint=True,
)


def web_search_allowed() -> bool:
    """Read the server's cost opt-in for each request."""
    return os.environ.get("MCP_ALLOW_WEB_SEARCH", "").lower() == "true"


# The name the lesson generator addresses. It must NOT be a generic word
# ("Learner", "Student": see lesson_cache.GENERIC_NAMES): those land in a
# private cache pool, so the lesson would never be shared with web users and
# its /lesson/<id> link (which serves only the shared pool) would 404. A plain
# first name goes to the shared pool and is then stripped from what MCP shows.
MCP_LEARNER_NAME = "Ayaan"


def _anonymised(lesson: dict) -> dict:
    """The lesson with the learner's name removed from every narration."""
    from backend.lesson_cache import depersonalize, personalize

    return personalize(depersonalize(lesson, MCP_LEARNER_NAME), "")


LINK_CHECK_SECONDS = 3.0


async def _stored(lesson_id: str | None) -> bool:
    """Whether the lesson really is in the shared cache, so its link will open.

    The cache write can be skipped (cache off, quiz failed) or fail (database
    down); a link to a lesson that was never stored would only 404.
    """
    if not lesson_id:
        return False
    from backend.lesson_cache import peek_lesson

    try:
        with anyio.fail_after(LINK_CHECK_SECONDS):
            return await peek_lesson(lesson_id) is not None
    except Exception:  # noqa: BLE001 - no link is the safe answer
        return False


def lesson_path(lesson_id: str | None) -> str | None:
    """The board path of a stored lesson, on whichever site serves Sir Jee."""
    return f"/lesson/{quote(lesson_id, safe='')}" if lesson_id else None


def lesson_link(lesson_id: str | None) -> str | None:
    """A full board link: PUBLIC_APP_URL, else the site an HTTP call came in on.

    Over stdio there is no site to name without PUBLIC_APP_URL; the outline
    still carries the path.
    """
    from backend.mcp_access import SITE_BASE

    base = (os.environ.get("PUBLIC_APP_URL", "").strip() or SITE_BASE.get()).rstrip("/")
    path = lesson_path(lesson_id)
    return f"{base}{path}" if base and path else None


async def make_lesson(
    topic: str, age: str, level: str, length: str, language: str,
    include_quiz: bool, web_search: bool, progress: Callable[[dict], None] | None,
) -> dict:
    """Validate a request and run the lazy generator within the shared budget."""
    from backend.mcp_authoring import normalize_request

    req = normalize_request(topic, age, level, length, language)
    topic, band, level, language = req["topic"], req["age_group"], req["level"], req["language"]
    if web_search and not web_search_allowed():
        raise ToolError(
            "web search is switched off for MCP on this server (it costs about 30x more); ask without it"
        )

    loop = asyncio.get_running_loop()
    slots = _SLOTS.get(loop)
    if slots is None:
        slots = asyncio.Semaphore(MAX_CONCURRENT_LESSONS)
        _SLOTS[loop] = slots
    # Acquire in this task under a cancel scope: on Python 3.10/3.11,
    # asyncio.wait_for(sem.acquire()) can lose a slot that was granted just as
    # the timeout fired.
    acquired = False
    with anyio.move_on_after(LESSON_SLOT_WAIT_SECONDS):
        await slots.acquire()
        acquired = True
    if not acquired:
        raise ToolError("Sir Jee is already making a lesson: try again in a minute")
    try:
        try:
            with anyio.fail_after(LESSON_TIMEOUT_SECONDS):
                from backend.a2a_agents import hops

                # The same agent pipeline as the website: the lesson agent asks the
                # research agent for facts and a fact-check, and the narration agent
                # records the opening lines; in-process when the agents are down.
                lesson, misses, made_by = await hops.make_lesson(
                    topic=topic, name=MCP_LEARNER_NAME, age_group=band, difficulty=level,
                    language=language, length=length, include_quiz=include_quiz,
                    web_search=web_search, trace=None, progress=progress,
                )
                await _queue_glyph_misses(misses, topic, lesson.get("lesson_id", ""))
                from backend.lesson_cache import name_bucket

                # Only shared-pool lessons can be opened by link (see lesson_api).
                lesson["_shareable"] = (
                    name_bucket(MCP_LEARNER_NAME, topic) == "*"
                    and await _stored(lesson.get("lesson_id"))
                )
                shown = _anonymised(lesson)
                shown["_made_by"] = made_by
                return shown
        except (TimeoutError, asyncio.TimeoutError):
            hint = ("the model providers may be slow right now: try again in a minute"
                    if req["length"] == "micro" else "try length 'micro' or 'short'")
            raise ToolError(f"the lesson took longer than {LESSON_TIMEOUT_SECONDS:g} s: {hint}") from None
        except ValueError:
            raise ToolError("Sir Jee could not make a valid lesson for that topic: try rephrasing it") from None
        except Exception:
            logger.exception("MCP lesson generation failed")
            raise ToolError("lesson generation failed inside Sir Jee: try again later") from None
    finally:
        slots.release()


async def _queue_glyph_misses(misses: list[str], topic: str, lesson_id: str) -> None:
    """Record drawings the lesson wanted and the library lacks (demand for new art)."""
    from backend import glyph_queue

    for wanted in misses:
        try:
            await glyph_queue.submit(wanted, topic=topic, lesson_key=lesson_id)
        except Exception:  # the lesson is made; art demand is a bonus
            logger.warning("could not record the missing drawing %r", wanted, exc_info=True)
            return


def lesson_outline(lesson: dict, *, detail: str) -> dict:
    """Group board narrations into a small scene outline."""
    steps = lesson.get("steps") or []
    quizzes = lesson.get("quizzes") or []
    scenes: dict[int, dict] = {}
    for step in steps:
        if not isinstance(step, dict):
            continue
        index = step.get("scene", 0)
        if not isinstance(index, int) or index < 0:
            continue
        scene = scenes.setdefault(index, {
            "index": index, "title": step.get("scene_title") or f"Scene {index + 1}", "points": [],
        })
        narration = step.get("narration")
        if isinstance(narration, str) and len(scene["points"]) < 6:
            point = " ".join(narration.split())
            if point:
                scene["points"].append(point if len(point) <= 300 else point[:297] + "...")
    lesson_id = lesson.get("lesson_id")
    outline = {
        "lesson_id": lesson_id, "title": lesson.get("title"),
        "from_cache": bool(lesson.get("from_cache", False)),
        "scene_count": lesson.get("scene_count") or len(scenes),
        "scenes": [scenes[index] for index in sorted(scenes)],
        "quiz_count": sum(
            len(checkpoint.get("questions") or [])
            for checkpoint in quizzes if isinstance(checkpoint, dict)
        ),
        "link": lesson_link(lesson_id) if lesson.get("_shareable", True) else None,
        "link_path": lesson_path(lesson_id) if lesson.get("_shareable", True) else None,
    }
    if lesson.get("_made_by"):
        outline["made_by"] = lesson["_made_by"]
    review = lesson.get("fact_check")
    if isinstance(review, dict):
        outline["fact_check"] = {k: review[k] for k in ("checked", "corrected", "via") if k in review}
    research = lesson.get("research")
    if isinstance(research, dict) and research.get("web_search"):
        outline["research"] = {k: research.get(k) for k in ("grounded", "cached", "model")}
    if detail == "full":
        outline.update(steps=steps, quizzes=quizzes)
    return outline


def render_outline(outline: dict, topic: str) -> str:
    """Render an outline as plain text for an MCP conversation."""
    lines = [
        outline.get("title") or topic,
        f"Lesson id: {outline.get('lesson_id') or '(unavailable)'}",
        "Open on the board: " + (
            outline.get("link")
            or (f"{outline['link_path']} on the Sir Jee website (set PUBLIC_APP_URL on the server for a full link)"
                if outline.get("link_path") else "(not stored, so no board link)")
        ),
    ]
    for scene in outline.get("scenes", []):
        lines.append(f"Scene {scene['index'] + 1}: {scene['title']}")
        lines.extend(f"- {point}" for point in scene["points"])
    lines.append(f"Quiz questions: {outline.get('quiz_count', 0)}")
    research = outline.get("research")
    if research and research.get("grounded"):
        lines.append("Research: web search" + (f" ({research['model']})" if research.get("model") else "")
                     + (", reused from Sir Jee's research cache" if research.get("cached") else ""))
    elif research:
        lines.append("Research: web search was asked for, but no search provider answered (quota or outage), "
                     "so this lesson was written from the model's own knowledge and not fact-checked. "
                     "Try again later with fresh research.")
    review = outline.get("fact_check")
    if review:
        lines.append(f"Fact-checked: {review.get('checked', 0)} lines, {review.get('corrected', 0)} corrected")
    if outline.get("from_cache"):
        lines.append("(from Sir Jee's lesson cache)")
    return "\n".join(lines)


QUIZ_LENGTH_PREFERENCE = ("short", "detailed", "max", "micro")


async def cached_quiz_lesson(topic: str, age: str, level: str, language: str) -> dict | None:
    """A stored lesson on this topic, of any length, that has a usable quiz.

    Every length is looked up in one bounded database query, and the first
    usable one in QUIZ_LENGTH_PREFERENCE order wins. Bad input or an
    unreachable cache just means "nothing stored".
    """
    from backend import mcp_authoring as authoring

    try:
        reqs = [authoring.normalize_request(topic, age, level, length, language)
                for length in QUIZ_LENGTH_PREFERENCE]
    except Exception:  # noqa: BLE001 - make_lesson reports bad input properly
        return None
    for lesson in await authoring.find_cached_many(reqs, True):
        if lesson is not None and quiz_items(lesson):
            return lesson
    return None


def quiz_items(lesson: dict) -> list[dict]:
    """Flatten validated checkpoints and discard malformed questions."""
    items: list[dict] = []
    for checkpoint in lesson.get("quizzes") or []:
        if not isinstance(checkpoint, dict):
            continue
        questions = checkpoint.get("questions")
        if not isinstance(questions, list):
            continue
        for question in questions:
            if not isinstance(question, dict):
                continue
            text = question.get("question")
            raw_options = question.get("options")
            if isinstance(raw_options, dict):
                options = raw_options
            elif isinstance(raw_options, list) and len(raw_options) == 4:
                if all(
                    isinstance(option, dict) and isinstance(option.get("label"), str)
                    for option in raw_options
                ):
                    options = {option.get("label"): option.get("text") for option in raw_options}
                elif all(isinstance(option, str) for option in raw_options):
                    options = dict(zip(_LABELS, raw_options))
                else:
                    continue
            else:
                continue
            answer = question.get("correct")
            if (
                not isinstance(text, str) or not text.strip()
                or not isinstance(answer, str) or answer not in _LABELS
                or set(options) != set(_LABELS)
                or any(not isinstance(value, str) or not value.strip() for value in options.values())
            ):
                continue
            explanation = question.get("explanation")
            items.append({
                "question": text, "options": {label: options[label] for label in _LABELS},
                "answer": answer, "explanation": explanation if isinstance(explanation, str) else "",
            })
    return items


def render_quiz(items: list[dict], topic: str) -> str:
    """Render questions with their answer letters and explanations."""
    lines = [f"Quiz: {topic}"]
    for index, item in enumerate(items, 1):
        lines.append(f"Q{index}. {item['question']}")
        lines.extend(f"   {label}) {item['options'][label]}" for label in _LABELS)
        why = f" - {item['explanation']}" if item.get("explanation") else ""
        lines.append(f"   Answer: {item['answer']}{why}")
    return "\n".join(lines)


@asynccontextmanager
async def _progress_sink(ctx: Context) -> AsyncIterator[Callable[[dict], None]]:
    """Drain synchronous stage events without blocking the lesson generator."""
    queue: asyncio.Queue[dict | None] = asyncio.Queue()

    def emit(event: dict) -> None:
        if event.get("type") == "stage":
            queue.put_nowait(event)

    async def drain() -> None:
        count = 0
        while True:
            event = await queue.get()
            if event is None:
                return
            count += 1
            try:
                await ctx.report_progress(
                    progress=count, total=None,
                    message=f"{event.get('stage', '')} {event.get('status', '')}".strip(),
                )
            except Exception:
                logger.debug("MCP progress report dropped", exc_info=True)

    worker = asyncio.create_task(drain())
    try:
        yield emit
    finally:
        queue.put_nowait(None)
        with anyio.move_on_after(1.0, shield=True):
            await worker
        worker.cancel()
        with anyio.CancelScope(shield=True):
            await asyncio.gather(worker, return_exceptions=True)


def _text_result(text: str, structured: dict) -> types.CallToolResult:
    return types.CallToolResult(
        content=[types.TextContent(type="text", text=text)], structured_content=structured,
    )


def _ready(lesson: dict, topic: str, detail: str, **extra) -> types.CallToolResult:
    outline = lesson_outline(lesson, detail=detail)
    outline.update(status="ready", **extra)
    text = render_outline(outline, topic)
    notes = extra.get("notes") or []
    if notes:
        text += "\nValidator notes (repaired or dropped):\n" + "\n".join(f"- {n}" for n in notes)
    if extra.get("next_step"):
        text += f"\nNEXT: {extra['next_step']}"
    if extra.get("why_no_link"):
        text += f"\nNo board link: {extra['why_no_link']}"
    return _text_result(text, outline)


def register(server: MCPServer) -> None:
    """Register generate_lesson, submit_lesson, draw_figure, check_figure, make_quiz and submit_quiz."""
    from backend import mcp_authoring as authoring

    @server.tool(
        description=(
            "Make a Sir Jee whiteboard lesson. On this server you (the calling model) write the lesson, "
            "so Sir Jee spends no AI credits: this returns Sir Jee's lesson brief (board format, audience "
            "and length rules) with status 'write_lesson'; write the lesson JSON and call submit_lesson. "
            "If the lesson is already stored it is returned at once with status 'ready' and a board link: "
            "then there is nothing to write (fresh=true asks for the brief anyway, to write a new version). "
            "Prefer trace_algorithm for a single procedure. detail='full' includes all board steps (large)."
        ),
        annotations=_ANNOTATIONS,
    )
    async def generate_lesson(
        topic: str, age: str = "18-25", level: str = "beginner",
        length: Literal["micro", "short", "detailed", "max"] = "short",
        language: Literal["english", "urdu"] = "english", include_quiz: bool = False,
        web_search: bool = False, detail: Literal["outline", "full"] = "outline", fresh: bool = False,
        *, ctx: Context,
    ) -> types.CallToolResult:
        caller = caller_from(ctx)
        if authoring.lesson_engine() == "server":
            require_lesson_access(caller)
            check_rate(caller, "lesson")
            async with _progress_sink(ctx) as progress:
                lesson = await make_lesson(topic, age, level, length, language, include_quiz, web_search, progress)
            outline = lesson_outline(lesson, detail=detail)
            outline.update(status="ready", engine="server")
            return _text_result(render_outline(outline, topic), outline)
        check_rate(caller, "trace")
        req = authoring.normalize_request(topic, age, level, length, language)
        cached = None if fresh else await authoring.find_cached(req, include_quiz)
        if cached is not None:
            return _ready(cached, req["topic"], detail, engine="client", next_step=(
                "This lesson is already stored: give the user its board link. Nothing to write. To write a "
                "new version anyway, call generate_lesson again with fresh=true and submit with replace=true."))
        brief = authoring.lesson_brief(req, include_quiz, web_search)
        text = authoring.render_brief(brief)
        if not caller.authenticated:
            # Said before the caller writes a whole lesson, not after.
            brief["notice"] = ("You are not signed in: submit_lesson will check your lesson but not store it, "
                               "so there will be no board link. Connect with an API token to keep it.")
            text = brief["notice"] + "\n\n" + text
        return _text_result(text, brief)

    @server.tool(
        description=(
            "Submit a lesson you wrote from generate_lesson's brief. Sir Jee checks it with its own board "
            "validators (no AI credits), stores it and returns the outline, the lesson id and a link to "
            "watch it on Sir Jee's board. Pass the same topic/age/level/length/language/include_quiz as "
            "the brief and the lesson JSON object ({title, scenes[, quizzes][, figures]}) in `lesson`; "
            "a lesson already stored for the same settings is kept unless replace=true; "
            "`figures` holds the moving figures and dry runs you drew with draw_figure. If it is "
            "rejected, the error says what to fix: fix it and submit again."
        ),
        annotations=types.ToolAnnotations(
            readOnlyHint=False, destructiveHint=False, idempotentHint=True, openWorldHint=False,
        ),
    )
    async def submit_lesson(
        topic: str, lesson: dict[str, Any], age: str = "18-25", level: str = "beginner",
        length: Literal["micro", "short", "detailed", "max"] = "short",
        language: Literal["english", "urdu"] = "english", include_quiz: bool = False,
        detail: Literal["outline", "full"] = "outline", replace: bool = False, *, ctx: Context,
    ) -> types.CallToolResult:
        caller = caller_from(ctx)
        check_rate(caller, "trace")
        req = authoring.normalize_request(topic, age, level, length, language)
        settings = {"age": req["age_group"], "level": req["level"], "length": req["length"],
                    "language": req["language"], "include_quiz": include_quiz, "replace": replace}
        try:
            result, notes = authoring.accept_lesson(req, include_quiz, lesson)
        except ToolError as exc:
            # A rejected lesson is the most useful thing for the admin to see.
            await submissions.record(submissions.build_entry(
                "submit_lesson", "rejected", caller=caller, ctx=ctx, topic=req["topic"],
                settings=settings, error=str(exc), submitted=lesson,
                title=lesson.get("title") if isinstance(lesson, dict) else None))
            raise
        sent_figures = lesson.get("figures") if isinstance(lesson, dict) else None
        # Every validator note is something Sir Jee had to fix or fill in.
        repairs = len(notes)
        notes = [*notes, *authoring.picture_notes(result, req["length"])]
        stored, key, kept, improved = False, None, False, False
        before = (await authoring.stored_repairs(req, include_quiz)
                  if caller.authenticated and not replace else None)
        if before is not None and repairs >= before:
            # A later submit that is no cleaner must not silently replace the stored one.
            key, stored, kept = authoring.client_key(req, include_quiz), True, True
            how = ("Fix the notes above so yours needs fewer repairs, or pass replace=true" if repairs
                   else "Neither needed repairs, so pass replace=true")
            notes = [*notes, (f"a lesson for these settings is already stored and was KEPT: it needed {before} "
                              f"repair(s), this one {repairs}. The link below is the stored one. {how} "
                              "to store your version instead.")]
        elif caller.authenticated:
            key = await authoring.store_lesson(req, include_quiz, result, repairs)
            stored = await _stored(key)
            if stored and before is not None:
                improved = True
                notes = [*notes, (f"this version replaced the stored one: it needed {repairs} repair(s), "
                                  f"the stored one {before}")]
        outcome = ("kept" if kept else "replaced" if stored and (replace or improved) else "stored" if stored
                   else "not_stored" if caller.authenticated else "anonymous")
        await submissions.record(submissions.build_entry(
            "submit_lesson", outcome, caller=caller, ctx=ctx, topic=req["topic"], settings=settings,
            lesson_id=key if stored else None, title=result.get("title"), notes=notes,
            scenes=result.get("scene_count"), steps=len(result.get("steps") or []),
            figures_sent=len(sent_figures) if isinstance(sent_figures, list) else 0,
            diagrams=sum(1 for s in result.get("steps") or [] for b in s.get("blocks") or []
                         if isinstance(b, dict) and b.get("glyph_spec")),
            moving_pictures=authoring.moving_pictures(result),
            submitted=lesson, lesson=result))
        result["lesson_id"] = key if stored else None
        result["_shareable"] = stored
        extra: dict[str, Any] = {"engine": "client", "stored": stored, "notes": notes,
                                 "moving_pictures": authoring.moving_pictures(result),
                                 "picture_floor": authoring.picture_floor(req["length"])}
        if not stored:
            extra["why_no_link"] = (
                "the lesson store is unreachable right now" if caller.authenticated
                else "anonymous HTTP callers are not stored; use an API token for a board link"
            )
        return _ready(result, req["topic"], detail, **extra)

    @server.tool(
        description=(
            "Get Sir Jee's rules for drawing one MOVING figure (a labelled textbook diagram whose parts "
            "move) or one step-by-step dry run, so you draw it with your own model and Sir Jee spends no "
            "AI credits. subject = the figure's glyph name in your lesson (omit it to let the lesson pick "
            "what to show); labels = the part names your lesson prints; kind = auto|figure|trace. A "
            "procedure Sir Jee can compute comes back with status 'computed' and needs no drawing. Then "
            "check the result with check_figure and add it to the lesson's \"figures\" list."
        ),
        annotations=types.ToolAnnotations(
            readOnlyHint=True, destructiveHint=False, idempotentHint=True, openWorldHint=False,
        ),
    )
    async def draw_figure(
        topic: str, subject: str = "", labels: list[str] = [],  # noqa: B006 - pydantic copies defaults
        kind: Literal["auto", "figure", "trace"] = "auto", *, ctx: Context,
    ) -> types.CallToolResult:
        check_rate(caller_from(ctx), "trace")
        brief = authoring.figure_brief(topic, subject, labels, kind)
        text = (f"Sir Jee {brief['kind']} brief for: {brief['subject'] or brief['topic']}\n"
                f"STATUS: {brief['status']}\nNEXT: {brief['next_step']}")
        if brief["instructions"]:
            text += f"\n\n=== DRAWING RULES ===\n{brief['instructions']}"
        return _text_result(text, brief)

    @server.tool(
        description=(
            "Check a figure or dry-run spec you drew from draw_figure with the board's own checks (no AI "
            "credits). For a figure it returns a PNG of your drawing: each anchor dot with its name, travel "
            "paths in red. Look at it as a strict examiner (missing parts, parts not joined, paths through "
            "empty space) and fix the spec. For a dry run it returns the replay, step by step. rank 2 = a "
            "clean moving figure; usable=false means the board would reject it."
        ),
        annotations=types.ToolAnnotations(
            readOnlyHint=True, destructiveHint=False, idempotentHint=True, openWorldHint=False,
        ),
    )
    async def check_figure(
        spec: dict[str, Any], subject: str = "", *, ctx: Context,
    ) -> types.CallToolResult:
        import base64

        caller = caller_from(ctx)
        check_rate(caller, "trace")
        report = await anyio.to_thread.run_sync(authoring.check_figure, spec, subject)
        png = report.pop("png", None)
        replay = report.pop("replay", None)
        await submissions.record(submissions.build_entry(
            "check_figure", "usable" if report["usable"] else "unusable", caller=caller, ctx=ctx,
            subject=subject or (spec.get("name") if isinstance(spec, dict) else None), kind=report.get("kind"),
            rank=report.get("rank"), problems=list(report.get("problems") or [])[:40], spec=spec))
        verdict = ("REJECTED: the board would not show this" if not report["usable"]
                   else f"usable, rank {report.get('rank')} of 2")
        lines = [f"{report['kind']} check: {verdict}"]
        if report["kind"] == "figure" and report["usable"]:
            lines.append(f"{report['shapes']} shapes, moves: {report['moves']}, parts: {', '.join(report['parts'])}")
        if report["problems"]:
            lines.append("Problems to fix:\n" + "\n".join(f"- {p}" for p in report["problems"]))
        if replay:
            lines.append("Replay as the board plays it:\n" + replay)
            report["replay"] = replay
        if png:
            lines.append("The picture below is your drawing as the board's checker renders it.")
        content: list = [types.TextContent(type="text", text="\n".join(lines))]
        if png:
            content.append(types.ImageContent(type="image", data=base64.b64encode(png).decode(),
                                              mime_type="image/png"))
        report["has_picture"] = bool(png)
        return types.CallToolResult(content=content, structured_content=report)

    @server.tool(
        description=(
            "Make a multiple-choice quiz. On this server you (the calling model) write the questions, so "
            "Sir Jee spends no AI credits: this returns the quiz rules with status 'write_quiz'; write the "
            "questions and call submit_quiz, which checks them."
        ),
        annotations=_ANNOTATIONS,
    )
    async def make_quiz(
        topic: str, age: str = "18-25", level: str = "beginner",
        language: Literal["english", "urdu"] = "english", count: int = 5, *, ctx: Context,
    ) -> types.CallToolResult:
        caller = caller_from(ctx)
        if not authoring.MIN_QUIZ_QUESTIONS <= count <= authoring.MAX_QUIZ_QUESTIONS:
            raise ToolError(f"count must be {authoring.MIN_QUIZ_QUESTIONS}-{authoring.MAX_QUIZ_QUESTIONS}")
        if authoring.lesson_engine() == "server":
            require_lesson_access(caller)
            # A stored lesson of any length already has a checked quiz: reuse it
            # before paying for a new lesson.
            lesson = await cached_quiz_lesson(topic, age, level, language)
            if lesson is None:
                check_rate(caller, "lesson")
                async with _progress_sink(ctx) as progress:
                    lesson = await make_lesson(topic, age, level, "short", language, True, False, progress)
            items = quiz_items(lesson)[:count]
            if not items:
                raise ToolError("Sir Jee made the lesson but no quiz this time: try again")
            return _text_result(render_quiz(items, topic), {
                "status": "ready", "engine": "server", "topic": topic,
                "lesson_id": lesson.get("lesson_id"), "from_cache": bool(lesson.get("from_cache")),
                "quiz_count": len(items), "questions": items,
            })
        check_rate(caller, "trace")
        req = authoring.normalize_request(topic, age, level, "short", language)
        brief = authoring.quiz_brief(req["topic"], req["age_group"], req["level"], req["language"], count)
        return _text_result(
            f"Sir Jee quiz brief for: {brief['topic']}\nNEXT: {brief['next_step']}\n\n{brief['instructions']}",
            brief,
        )

    @server.tool(
        description=(
            "Check a quiz you wrote from make_quiz's rules (no AI credits): each question needs 4 options "
            "A-D, one answer letter and a one-sentence explanation. Returns the cleaned quiz, plus any "
            "problems to fix."
        ),
        annotations=types.ToolAnnotations(
            readOnlyHint=True, destructiveHint=False, idempotentHint=True, openWorldHint=False,
        ),
    )
    async def submit_quiz(topic: str, questions: list[dict[str, Any]], *, ctx: Context) -> types.CallToolResult:
        caller = caller_from(ctx)
        check_rate(caller, "trace")
        topic = authoring.clean_topic(topic)
        items, problems = authoring.accept_quiz(questions)
        await submissions.record(submissions.build_entry(
            "submit_quiz", "ready" if items else "rejected", caller=caller, ctx=ctx, topic=topic,
            accepted=len(items), problems=list(problems)[:40], questions=questions))
        if not items:
            raise ToolError("no valid questions: " + "; ".join(problems))
        text = render_quiz(items, topic)
        kept = [p for p in problems if "kept, but" in p]
        dropped = [p for p in problems if p not in kept]
        if dropped:
            text += "\nLeft out:\n" + "\n".join(f"- {p}" for p in dropped)
        if kept:
            text += "\nKept, with a note:\n" + "\n".join(f"- {p}" for p in kept)
        return _text_result(text, {"status": "ready", "topic": topic, "questions": items, "problems": problems})
