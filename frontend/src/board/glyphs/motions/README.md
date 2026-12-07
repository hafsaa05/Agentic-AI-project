# Glyph motion overlays

Each `<name>.json` here makes the stock glyph `<name>` move on the board. The
format is `MotionSpec` in `../../rigs/motionSpec.ts`: named **parts** (indices
into the glyph's `build()` output), a **period**, optional named **states** for
staged processes, and **motions** from a fixed vocabulary: `rotate`, `swing`,
`slide`, `travel` (a part carried along a path: a projectile, an electron),
`link` (a rod whose ends stay pinned to two moving parts: a connecting rod, a
spring), `pulse`, `flow`, `flash`, `highlight`, `fade`.

The registry compiles every overlay at import, so a broken one fails the build
rather than a lesson. Glyphs synthesised at runtime carry the same motion
inline: a `part` on each shape plus a `motion` block in the spec.

## Three ways a figure gets motion

| Source | When | Checked by |
|---|---|---|
| Overlay in this folder | build time, for stock glyphs | board checks + vision critic |
| Live glyph (`backend/live_glyph.py`) | during the lesson request, for an object with no stock art: one model call returns art and motion together | board checks only (`glyphs/runtime.ts`) |
| Model-drawn figure (`rigs/liveMotion.ts`) | in the lesson itself: `part` on the figure's items plus a `motion` block | board checks only |

The last two have no critic, so the board repairs and fits their motion and
falls back to a still figure rather than show one that tears or leaves its box.
To look at what a real lesson produced:

```bash
LIVE_LESSON=path/to/lesson.json npm run glyphs:live   # writes rig-previews/live/
```

## Making and checking motion

```bash
# author + check + review motion for every glyph that has none (Gemini)
python -m backend.glyph_animate --all
# or a few, replacing what is there
python -m backend.glyph_animate --names pendulum heart --redo

npm run glyphs:catalog    # indexed renders + primitive tables the author reads
npm run glyphs:motion     # check drafts in _work/drafts with the board's own code
npm run glyphs:manifest   # regenerate the staged-rig list for the prompt (both copies)
npm run glyphs:gallery    # bake every glyph, animated, into rig-previews/index.html
```

`_work/` is scratch (git-ignored): catalog renders, drafts, four-phase strips the
critic judged, per-draft previews, and `results.json` with each glyph's
status: `passed` (critic approved), `unreviewed` (board-checked, critic never
passed it) or `fallback` (a conservative flow/fade, used only when no authored
motion survived the checks).

## Viewing the results

Open `frontend/rig-previews/index.html` in a browser. Motion is baked into the
page as frames, so viewing it costs no tokens and needs no server.
