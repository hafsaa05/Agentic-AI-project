"""Live progress for lesson generation — what the learner watches while they wait.

Writing a lesson takes 25-55s (research and quiz add more), and a spinner with
timed fake messages makes that feel like a hang. The generator reports what it is
REALLY doing instead: which stage runs, and — while the lesson model streams its
JSON — each scene title, heading and diagram the moment it has been written. The
loading screen turns those into a board plan that fills in as Sir Jee "thinks".

Everything here is best-effort decoration. A progress sink that throws, or a
stream this watcher cannot make sense of, must never cost the learner a lesson.
"""

import json
import logging
import re
from typing import Callable

logger = logging.getLogger(__name__)

ProgressSink = Callable[[dict], None]

# A complete JSON string body: stops at the first unescaped quote, so a string
# still being streamed never matches half-written.
_STR = r'"((?:[^"\\]|\\.)*)"'
_TITLE_RE = re.compile(r'\{\s*"title"\s*:\s*' + _STR)
_SCENE_RE = re.compile(r'"scene_title"\s*:\s*' + _STR)
_BLOCK_RE = re.compile(r'"block"\s*:\s*"(\w+)"')
_KIND_RE = re.compile(r'"kind"\s*:\s*' + _STR)
_CAPTION_RE = re.compile(r'"caption"\s*:\s*' + _STR)
_TEXT_RE = re.compile(r'^\s*,\s*"text"\s*:\s*' + _STR)

# Re-scan only after this much new text: the whole buffer is re-read each time,
# and a lesson streams in a few hundred small deltas.
_SCAN_EVERY_CHARS = 120

# Research lines worth showing as "did you know" cards.
_FACT_MIN, _FACT_MAX, _FACTS_LIMIT = 40, 170, 6


def _unescape(raw: str) -> str:
    try:
        return json.loads(f'"{raw}"')
    except ValueError:
        return raw


def safe_emit(sink: ProgressSink | None, event: dict) -> None:
    """Deliver one event, swallowing sink failures — progress is never load-bearing."""
    if sink is None:
        return
    try:
        sink(event)
    except Exception as e:  # noqa: BLE001 — a broken sink must not fail generation
        logger.debug("[PROGRESS] sink dropped %s event: %s", event.get("type"), e)


class LessonStreamWatcher:
    """Turns the lesson model's streamed JSON into plan events as it is written.

    Items are emitted by position (the Nth scene, the Nth diagram), so a stream
    that restarts after a retry re-emits nothing the learner has already seen.
    """

    def __init__(self, sink: ProgressSink) -> None:
        self._sink = sink
        self._buf = ""
        self._scanned_len = 0
        self._title_sent = False
        self._scenes_sent = 0
        self._blocks_sent = 0

    def feed(self, delta: str | None) -> None:
        """Add streamed text; None means the model started its answer over."""
        if delta is None:
            self._buf = ""
            self._scanned_len = 0
            return
        self._buf += delta
        if len(self._buf) - self._scanned_len >= _SCAN_EVERY_CHARS:
            self.scan()

    def finish(self, text: str) -> None:
        """The final answer is in: emit whatever of its plan is still unsent."""
        self._buf = text
        self.scan(final=True)

    def scan(self, final: bool = False) -> None:
        """Emit everything complete in the buffer that has not been sent yet."""
        self._scanned_len = len(self._buf)
        buf = self._buf

        if not self._title_sent:
            m = _TITLE_RE.search(buf)
            if m:
                self._title_sent = True
                safe_emit(self._sink, {"type": "title", "text": _unescape(m.group(1))})

        scenes = list(_SCENE_RE.finditer(buf))
        # A block belongs to the last scene title written before it.
        scene_starts = [m.start() for m in scenes]

        blocks = list(_BLOCK_RE.finditer(buf))
        # The last block may still be mid-write; it is complete once another
        # block follows it, or the answer has finished.
        closed = len(blocks) if final else max(len(blocks) - 1, 0)

        # Scenes and blocks interleave in the document, so walk them in order —
        # the screen fills in top-down exactly as the model wrote it.
        events: list[tuple[int, dict]] = []
        for i in range(self._scenes_sent, len(scenes)):
            events.append((scenes[i].start(), {
                "type": "scene", "index": i, "title": _unescape(scenes[i].group(1)),
            }))
        self._scenes_sent = len(scenes)

        for i in range(self._blocks_sent, closed):
            m = blocks[i]
            end = blocks[i + 1].start() if i + 1 < len(blocks) else len(buf)
            body = buf[m.end():end]
            scene = sum(1 for s in scene_starts if s < m.start()) - 1
            event = self._block_event(m.group(1), body, max(scene, 0))
            if event:
                events.append((m.start(), event))
        self._blocks_sent = max(self._blocks_sent, closed)

        for _, event in sorted(events, key=lambda e: e[0]):
            safe_emit(self._sink, event)

    @staticmethod
    def _block_event(block: str, body: str, scene: int) -> dict | None:
        if block == "diagram":
            kind = _KIND_RE.search(body)
            caption = _CAPTION_RE.search(body)
            return {
                "type": "visual",
                "scene": scene,
                "kind": _unescape(kind.group(1)) if kind else "sketch",
                "caption": _unescape(caption.group(1)) if caption else "",
            }
        if block == "heading":
            text = _TEXT_RE.search(body)
            if text:
                return {"type": "point", "scene": scene, "text": _unescape(text.group(1))}
        return None


_MD_NOISE = re.compile(r"[*_`#>]+|\[(\d+)\]|\(https?://[^)]*\)")


def research_facts(research: str) -> list[str]:
    """Pick a few short, self-contained lines from research text for fact cards."""
    facts: list[str] = []
    seen: set[str] = set()
    for line in research.splitlines():
        text = _MD_NOISE.sub("", line).strip(" -•\t")
        text = re.sub(r"\s+([.,;:!?])", r"\1", text)  # "dust [1]." → "dust."
        if not (_FACT_MIN <= len(text) <= _FACT_MAX):
            continue
        # Headings and labels ("Key terms:") are not facts.
        if text.endswith(":") or not re.search(r"[a-zA-Z]{3,}\s+\w+\s+\w+", text):
            continue
        key = text.lower()
        if key in seen:
            continue
        seen.add(key)
        facts.append(text)
        if len(facts) >= _FACTS_LIMIT:
            break
    return facts
