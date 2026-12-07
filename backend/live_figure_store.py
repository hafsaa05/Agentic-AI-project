"""Keep every live figure that gets drawn.

A live figure is drawn for one lesson and would otherwise die with it. Each one
cost a model call and some of them are good, so they are all written here: one
JSON file per figure under ``LIVE_FIGURE_DIR``, holding the topic that asked
and the finished figure block exactly as the board renders it.

Plain files, not the database, on purpose: saving must work when the database
is unreachable, and a folder of JSON is something a person can open, review and
copy into the reviewed glyph library by hand.
"""

from __future__ import annotations

import json
import logging
import re
import time
from pathlib import Path

from backend import config

logger = logging.getLogger(__name__)

_ID = re.compile(r"^[a-z0-9_]{1,80}-\d{8}-\d{6}(?:-\d+)?$")


def _dir() -> Path:
    return Path(config.LIVE_FIGURE_DIR)


def save_figure(block: dict, topic: str, source: str) -> str | None:
    """Write one figure block to disk. Returns its id, or None. Never raises."""
    try:
        spec = block.get("glyph_spec") or {}
        name = re.sub(r"[^a-z0-9_]", "", str(spec.get("name", "figure")).removeprefix("live_"))[:80] or "figure"
        folder = _dir()
        folder.mkdir(parents=True, exist_ok=True)
        base = f"{name}-{time.strftime('%Y%m%d-%H%M%S')}"
        figure_id, n = base, 1
        while (folder / f"{figure_id}.json").exists():
            n += 1
            figure_id = f"{base}-{n}"
        record = {
            "id": figure_id,
            "topic": topic,
            "source": source,
            "saved_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
            "caption": block.get("caption"),
            "block": block,
        }
        (folder / f"{figure_id}.json").write_text(json.dumps(record, ensure_ascii=False, indent=1), encoding="utf-8")
        return figure_id
    except Exception as exc:  # noqa: BLE001 - keeping a copy must never cost the lesson
        logger.warning("[LIVE-FIGURE] not saved: %s", exc)
        return None


def list_figures(limit: int = 200) -> list[dict]:
    """Saved figures, newest first, without the drawings themselves."""
    out: list[dict] = []
    folder = _dir()
    if not folder.is_dir():
        return out
    files = sorted(folder.glob("*.json"), key=lambda p: p.stat().st_mtime, reverse=True)
    for path in files[:limit]:
        try:
            record = json.loads(path.read_text(encoding="utf-8"))
            spec = record["block"]["glyph_spec"]
            out.append({
                "id": record["id"], "topic": record.get("topic"), "caption": record.get("caption"),
                "source": record.get("source"), "saved_at": record.get("saved_at"),
                "kind": "trace" if spec.get("kind") == "trace" else "figure",
                "steps": len(spec.get("steps") or []),
                "shapes": len(spec.get("shapes") or []),
                "motions": [m.get("type") for m in (spec.get("motion") or {}).get("motions") or []],
            })
        except Exception:  # noqa: BLE001 - one unreadable file must not hide the rest
            continue
    return out


def load_figure(figure_id: str) -> dict | None:
    """One saved record, or None. The id is checked so it cannot leave the folder."""
    if not _ID.match(figure_id or ""):
        return None
    path = _dir() / f"{figure_id}.json"
    if not path.is_file():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        return None
