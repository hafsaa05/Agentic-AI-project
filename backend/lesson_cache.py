"""Serve stored lessons and research instead of regenerating them.

An identical ask — same topic, same audience, same length — currently costs a
full agent pipeline: a grounded web search (billed per prompt, not per token),
a multi-thousand-token lesson generation, and a quiz pass, for ~80s of latency.
Education traffic repeats heavily (a fixed exam syllabus repeats almost totally),
so the same lesson gets paid for over and over.

Two caches, because they invalidate on different things:

- ``lesson_cache`` — the finished, validated lesson. A hit skips everything.
- ``research_cache`` — the web-research summary, keyed on TOPIC ALONE. It still
  helps when the lesson misses, because the same topic asked at a different age,
  difficulty, language or length reuses identical facts. This is where the
  grounded-search fee lives, so it is the most valuable partial hit available.

Three correctness properties this module exists to guarantee:

1. **A prompt edit must invalidate the cache.** The key carries a fingerprint of
   the prompts that produced the lesson (computed by the caller from the prompt
   text itself, never a hand-maintained version constant — those get forgotten).
2. **A cached lesson must not greet the wrong learner.** Narrations address the
   learner by name. Names are swapped out for a placeholder on write and back in
   on read, and where that cannot be done safely the entry is bucketed by name
   instead of shared (see :func:`name_bucket`).
3. **A cache failure must never break a lesson.** Every DB call is best-effort
   and degrades to a normal generation, matching usage_store / replay_store.
"""

import copy
import hashlib
import logging
import re
import unicodedata
from datetime import datetime, timezone

from backend.config import (
    LESSON_CACHE_ENABLED,
    LESSON_CACHE_TTL_DAYS,
    RESEARCH_CACHE_TTL_DAYS,
)
from backend.database import lesson_cache, research_cache

logger = logging.getLogger(__name__)

# Substituted back to the real learner name when a cached lesson is served.
NAME_PLACEHOLDER = "{{name}}"

# Names too generic to swap safely: replacing every "learner" in a narration
# would rewrite ordinary sentences ("the learner sees the diagram"), not a form
# of address. Requests using one of these share a cache bucket among themselves
# rather than the global pool — "Learner" is the default name, so that bucket
# still absorbs a large share of traffic.
GENERIC_NAMES = frozenset(
    {"learner", "student", "user", "guest", "friend", "you", "anonymous", "sir", "kid", "child"}
)

_PUNCT = re.compile(r"[^\w\s]", re.UNICODE)
_WS = re.compile(r"\s+")


def normalize_topic(topic: str) -> str:
    """Fold a topic to its cache identity.

    Lowercased, accent-folded, punctuation stripped, whitespace collapsed — so
    "Photosynthesis!", "photosynthesis" and "  Photosynthesis  " are one entry.
    Word ORDER is preserved: "dog bites man" and "man bites dog" are different
    lessons, so sorting the words here would be a correctness bug, not a
    normalization win.
    """
    folded = unicodedata.normalize("NFKD", topic or "")
    folded = "".join(c for c in folded if not unicodedata.combining(c))
    return _WS.sub(" ", _PUNCT.sub(" ", folded.lower())).strip()


def _normalize_name(name: str) -> str:
    return _WS.sub(" ", _PUNCT.sub(" ", (name or "").lower())).strip()


def name_bucket(name: str, topic: str) -> str:
    """Which cache pool this request's name allows it to share.

    Returns ``"*"`` when the name can be swapped out safely, so the entry is
    reusable by every learner. Otherwise returns the normalized name, keeping the
    entry in a private pool.

    Two cases force a private pool:

    - a generic name (see :data:`GENERIC_NAMES`), which is a common word;
    - a name that also occurs in the topic — a lesson *about* someone called Ali
      would have "Ali" rewritten into the placeholder and then replaced with the
      next learner's name, corrupting the content.
    """
    normalized = _normalize_name(name)
    if not normalized or normalized in GENERIC_NAMES:
        return normalized or "anonymous"
    topic_words = set(normalize_topic(topic).split())
    if any(part in topic_words for part in normalized.split()):
        return normalized
    return "*"


def lesson_key(
    *,
    topic: str,
    age_group: str,
    difficulty: str,
    language: str,
    length: str,
    include_quiz: bool,
    dsl_version: int,
    prompt_fingerprint: str,
    name_bucket_value: str,
    web_search: bool = True,
) -> str:
    """Stable cache key for one lesson request.

    Every input that changes the OUTPUT belongs here. ``prompt_fingerprint`` is
    the important one: without it, editing a system prompt keeps serving lessons
    built by the old prompt — silently, forever, with no error to notice.
    """
    parts = [
        normalize_topic(topic),
        (age_group or "").strip().lower(),
        (difficulty or "").strip().lower(),
        (language or "").strip().lower(),
        (length or "").strip().lower(),
        "quiz" if include_quiz else "noquiz",
        f"dsl{dsl_version}",
        prompt_fingerprint,
        name_bucket_value,
    ]
    # Appended ONLY when search is off. An ungrounded lesson is a different
    # (thinner) lesson and must not be served to someone who asked for the
    # grounded one — but an unconditional part would change every key that
    # already exists and throw away the whole cache, narration audio
    # included, for a flag whose default reproduces today's behaviour.
    if not web_search:
        parts.append("nosearch")
    return hashlib.sha256("\x1f".join(parts).encode("utf-8")).hexdigest()


def research_key(topic: str, prompt_fingerprint: str) -> str:
    """Cache key for a research summary — topic and research prompt only.

    Deliberately independent of age, difficulty, language and length: the facts
    about photosynthesis do not change with the reader. Tailoring happens later,
    in the lesson agent, which already receives the age and difficulty guides.
    """
    return hashlib.sha256(
        "\x1f".join([normalize_topic(topic), prompt_fingerprint]).encode("utf-8")
    ).hexdigest()


# ── name placeholder round-trip ───────────────────────────────────

def _name_pattern(name: str) -> re.Pattern:
    """Whole-word, case-insensitive match for a learner's name.

    The boundary check matters: without it "Ali" would also match inside "Alice"
    and "quality". It uses lookarounds rather than ``\\b`` because ``\\b`` is
    defined between a word and a non-word character — so a name that ends in
    punctuation ("A. J. (Jr.)") followed by more punctuation has no boundary
    there and would never match at all.
    """
    return re.compile(rf"(?<!\w){re.escape(name.strip())}(?!\w)", re.IGNORECASE)


def depersonalize(lesson: dict, name: str) -> dict:
    """Return a copy of `lesson` with the learner's name replaced by the placeholder.

    Only step narrations are touched. That is the only place the lesson prompt
    asks the model to address the learner, and limiting the rewrite keeps it away
    from board text, headings and quiz questions where a name-shaped word is far
    more likely to be real content.
    """
    out = copy.deepcopy(lesson)
    stripped = (name or "").strip()
    if not stripped:
        return out
    pattern = _name_pattern(stripped)
    for step in out.get("steps") or []:
        narration = step.get("narration")
        if isinstance(narration, str):
            step["narration"] = pattern.sub(NAME_PLACEHOLDER, narration)
    return out


def strip_name_placeholder(text: str) -> str:
    """Remove the name placeholder, and the punctuation it leaves dangling.

    Narration AUDIO is shared across learners: it is content-addressed on the
    text (see backend/narration_store.audio_key), so substituting a real name
    would give every learner their own clip and undo the whole point of the
    cache. Leaving the placeholder in is worse still — the tutor reads
    "{{name}}" out loud. Dropping it is the only option that stays shareable,
    and the learner still sees their name in the on-screen caption, which is
    rendered from the client's own personalized copy of the lesson.
    """
    if NAME_PLACEHOLDER not in (text or ""):
        return text or ""
    # Eat the whitespace/comma BEFORE the placeholder but not after it, so
    # "So {{name}} we begin" keeps the space that separates the two words.
    cleaned = re.sub(r"[,\s]*" + re.escape(NAME_PLACEHOLDER), "", text)
    cleaned = _WS.sub(" ", cleaned).strip()
    # An address at the START of a line has its comma after it instead, and
    # removing the name leaves the sentence beginning ", look at this."
    cleaned = re.sub(r"^[,\s]+", "", cleaned)
    if cleaned and cleaned[0].islower():
        cleaned = cleaned[0].upper() + cleaned[1:]
    return cleaned


def personalize(lesson: dict, name: str) -> dict:
    """Return a copy of `lesson` with the placeholder replaced by `name`.

    An empty name would leave a bare "{{name}}" on screen, so the placeholder and
    any leftover spacing around it are removed instead.
    """
    out = copy.deepcopy(lesson)
    stripped = (name or "").strip()
    for step in out.get("steps") or []:
        narration = step.get("narration")
        if not isinstance(narration, str) or NAME_PLACEHOLDER not in narration:
            continue
        if stripped:
            step["narration"] = narration.replace(NAME_PLACEHOLDER, stripped)
        else:
            step["narration"] = strip_name_placeholder(narration)
    return out


# ── storage (best-effort; a cache failure degrades to a normal generation) ──

async def get_lesson(key: str) -> dict | None:
    """Fetch a cached lesson and count the hit. Returns None on miss or DB error."""
    if not LESSON_CACHE_ENABLED:
        return None
    try:
        doc = await lesson_cache.find_one_and_update(
            {"_id": key},
            {"$inc": {"hits": 1}, "$set": {"last_hit_at": datetime.now(timezone.utc)}},
        )
    except Exception as e:
        logger.warning("Lesson cache read failed for %s: %s", key[:12], e)
        return None
    if not doc:
        return None
    lesson = doc.get("lesson")
    return lesson if isinstance(lesson, dict) else None


async def peek_lesson(key: str) -> dict | None:
    """Fetch a cache entry WITHOUT counting a hit.

    Used by the narration endpoint, which reads a lesson to find the line to
    speak. Counting that as a lesson hit would inflate the metric the cache is
    judged by — hit rate has to mean "a lesson we did not have to generate".
    """
    if not LESSON_CACHE_ENABLED:
        return None
    try:
        return await lesson_cache.find_one({"_id": key})
    except Exception as e:
        logger.warning("Lesson cache peek failed for %s: %s", key[:12], e)
        return None


async def peek_lessons(keys: list[str]) -> dict[str, dict]:
    """Several cache entries in ONE query, keyed by id; no hits counted.

    One round trip on one pooled connection: looking keys up in parallel would
    open a fresh TLS connection per key on a cold pool, which on a remote
    database takes seconds each.
    """
    keys = list(dict.fromkeys(k for k in keys if k))
    if not LESSON_CACHE_ENABLED or not keys:
        return {}
    try:
        docs = await lesson_cache.find({"_id": {"$in": keys}}).to_list(length=len(keys))
    except Exception as e:
        logger.warning("Lesson cache peek failed for %d keys: %s", len(keys), e)
        return {}
    return {doc["_id"]: doc for doc in docs if isinstance(doc, dict) and "_id" in doc}


def _aware(value: object) -> datetime | None:
    if not isinstance(value, datetime):
        return None
    return value if value.tzinfo else value.replace(tzinfo=timezone.utc)


async def shared_lesson_ids(rows: list[dict]) -> dict[str, str]:
    """request_id -> id of the shared lesson that request made or was served.

    For the admin dashboard's Watch link on lessons with no screen recording
    (MCP and A2A callers never open a board). Each row carries request_id,
    topic, language, created_at, an optional lesson_id (recorded on cache hits)
    and `made_lesson`. Lessons cached since the link was recorded name their
    request (source_request_id); older ones are matched to the shared lesson of
    the same topic and language stored closest in time. Only shared lessons
    (name_bucket "*") are returned: /lesson/<id> serves nothing else. Any
    database error means no links, never a broken dashboard.
    """
    found: dict[str, str] = {}
    pending = [r for r in rows if r.get("request_id") and r.get("made_lesson")]
    if not LESSON_CACHE_ENABLED or not pending:
        return found
    try:
        hinted = {r["request_id"]: r["lesson_id"] for r in pending if r.get("lesson_id")}
        if hinted:
            docs = await lesson_cache.find(
                {"_id": {"$in": list(set(hinted.values()))}, "name_bucket": "*"}, {"_id": 1},
            ).to_list(length=len(hinted))
            shared = {d["_id"] for d in docs}
            found.update({rid: lid for rid, lid in hinted.items() if lid in shared})

        rids = [r["request_id"] for r in pending if r["request_id"] not in found]
        if rids:
            docs = await lesson_cache.find(
                {"source_request_id": {"$in": rids}, "name_bucket": "*"},
                {"_id": 1, "source_request_id": 1},
            ).to_list(length=len(rids))
            found.update({d["source_request_id"]: d["_id"] for d in docs})

        rest = [r for r in pending if r["request_id"] not in found and r.get("topic")]
        if rest:
            topics = list({normalize_topic(r["topic"]) for r in rest})
            docs = await lesson_cache.find(
                {"topic_normalized": {"$in": topics}, "name_bucket": "*"},
                {"_id": 1, "topic_normalized": 1, "language": 1, "created_at": 1},
            ).to_list(length=500)
            for r in rest:
                key = (normalize_topic(r["topic"]), (r.get("language") or "").lower())
                when = _aware(r.get("created_at"))
                candidates = [
                    d for d in docs
                    if (d.get("topic_normalized"), (d.get("language") or "").lower()) == key
                ]
                if not candidates:
                    continue
                if when is None:
                    best = max(candidates, key=lambda d: _aware(d.get("created_at")) or datetime.min.replace(tzinfo=timezone.utc))
                else:
                    best = min(
                        candidates,
                        key=lambda d: abs(((_aware(d.get("created_at")) or when) - when).total_seconds()),
                    )
                found[r["request_id"]] = best["_id"]
    except Exception as e:
        logger.warning("Could not link %d admin rows to their lessons: %s", len(pending), e)
    return found


async def put_lesson(key: str, lesson: dict, meta: dict) -> None:
    """Store a lesson. `meta` carries the human-readable params for debugging."""
    if not LESSON_CACHE_ENABLED:
        return
    try:
        await lesson_cache.update_one(
            {"_id": key},
            {
                "$set": {"lesson": lesson, **meta, "created_at": datetime.now(timezone.utc)},
                "$setOnInsert": {"hits": 0},
            },
            upsert=True,
        )
    except Exception as e:
        logger.warning("Lesson cache write failed for %s: %s", key[:12], e)


async def get_research(key: str) -> str | None:
    if not LESSON_CACHE_ENABLED:
        return None
    try:
        doc = await research_cache.find_one_and_update(
            {"_id": key},
            {"$inc": {"hits": 1}, "$set": {"last_hit_at": datetime.now(timezone.utc)}},
        )
    except Exception as e:
        logger.warning("Research cache read failed for %s: %s", key[:12], e)
        return None
    if not doc:
        return None
    text = doc.get("research")
    return text if isinstance(text, str) and text.strip() else None


async def put_research(key: str, topic: str, research: str) -> None:
    if not LESSON_CACHE_ENABLED or not research.strip():
        return
    try:
        await research_cache.update_one(
            {"_id": key},
            {
                "$set": {
                    "research": research,
                    "topic": topic,
                    "created_at": datetime.now(timezone.utc),
                },
                "$setOnInsert": {"hits": 0},
            },
            upsert=True,
        )
    except Exception as e:
        logger.warning("Research cache write failed for %s: %s", key[:12], e)


async def ensure_indexes() -> None:
    """Create TTL indexes for whichever caches are configured to expire.

    Called from the app lifespan. Mongo rejects a create_index that changes an
    existing index's options, so a changed TTL needs the old index dropped first
    — the warning below is what tells you that happened.
    """
    for collection, days, label in (
        (lesson_cache, LESSON_CACHE_TTL_DAYS, "lesson_cache"),
        (research_cache, RESEARCH_CACHE_TTL_DAYS, "research_cache"),
    ):
        if days <= 0:
            continue
        try:
            await collection.create_index("created_at", expireAfterSeconds=days * 86400)
        except Exception as e:
            logger.warning("Could not create TTL index on %s: %s", label, e)
