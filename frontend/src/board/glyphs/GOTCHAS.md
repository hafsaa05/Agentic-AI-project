# Glyph gotchas

Failure modes found while authoring the twelve glyphs and building the synthesis
pipeline. Every one of these shipped at least once. They are collected here
because each cost an iteration to find and none is visible from reading the code
that causes it.

## The dangerous class: things that fail silently

**Audit repair DELETES out-of-box primitives.** `repairDiagram` drops anything
crossing `0..W × 0..H` and returns the rest. That is the right safety net for
model-authored figures, but for code-owned art it means a vessel can vanish and
the picture still renders. Worse, the contact sheet re-audits the *repaired*
output, so a glyph with a missing part reports **clean**.

> Glyphs and draft specs are therefore audited **pre-repair**
> (`glyphs.test.ts`, `draftGlyphs.test.ts`). Never relax that.

Symptom: a part you know you drew is simply absent, and nothing complains.
The inferior vena cava disappeared twice this way before the rule existed.

**Cost lookups fall through to a default.** Unrelated but the same shape of bug:
`price_for` logs once and returns a plausible number, so a missing price row
under-reports forever instead of erroring. See `test_price_coverage.py`.

## Curve geometry

**Catmull-Rom overshoots at sparse points.** A control point is one sixth of the
distance to the *far* neighbour. Two points 400px apart therefore throw the curve
~66px past the endpoint.

- `tube()` used to spline across its own end caps, so a long tube described in
  few points bulged far outside the box and was deleted. Fixed by joining the two
  offset sides with a real semicircular arc, bounded by the radius by
  construction. Dense centrelines hid this for all twelve hand-authored glyphs.
- The same effect makes a `blob` with straight sides bulge outward. The water
  cycle's ocean escaped 36px off the left edge this way.

**`blob` (smoothClosed) rounds every corner.** A 3-point blob is a *hill*, not a
peak. Anything with corners, straight sides or a point wants `poly`.

**Arc bulge was invisible to containment.** `pathBBox` recorded only an arc's
endpoint, so every `arc()` in the library — Golgi stacks, the retina, mantle
convection — was never bounds-checked. Now uses proper centre-parameterisation
(`arcExtremes`). A loose `endpoint ± radius` bound is *not* an acceptable
substitute: it fails perfectly good shallow arcs.

**Rounded caps extend past your points.** A 24-wide tube caps with a 12px radius.
The lungs' trachea started at y=8 and reached y=−4. Keep ~12px of margin.

## Composition

**Draw order is depth**, and it is the only way to express occlusion. Vessels
that should sit behind a body are listed *before* it.

**A connector drawn last paints over what it enters.** Either stop at the wall or
draw it before the body so the body covers the join. The heart's SVC punched a
tube-coloured hole through the right atrium until this was fixed.

**Aim at where the wall actually is.** A lobe has no corners — at the height you
think its "bottom-left corner" is, the wall has already curved in toward the
centre. The IVC was aimed at (104, 174) when the atrium wall there was at x≈134,
so it dead-ended in muscle.

**Connected parts must overlap**, by 6–15px. Abutting exactly renders as a
detached floating stub.

**Chambers that float look wrong.** Four small lobes inside a large outline read
as balloons in a bag. Size them to nearly tile the interior and let the
body-coloured gaps between them *be* the septa.

## Labels

Cap is **10** per figure, placed top-to-bottom by anchor y — not in the order the
model listed them, which is worth knowing when writing test assertions.

**Anchor assignment is two-pass**: exact part names claim their anchor first,
then fuzzy matches take what is left. A taken anchor returns `null` rather than
falling through to second place. Real case: the model asked for both
`right_atrium` and the typo `right_atricle`, and the typo scores a **perfect 1.0**
against `right_atrium`. Falling through would have labelled `right_ventricle`
"Right atricle" — confidently wrong.

**Ambiguity is rejected, not guessed.** `"vena cava"` scores equally against
`superior_` and `inferior_vena_cava`, so it is dropped. Stems are 4 characters,
which is why `"mitochondria"` matches `mitochondrion` and `"aortic arch"` finds
`aorta`.

## Talking to the model (synthesis)

**Never put a literal `...` in a JSON template.** The model echoes it, and `...`
is not a value. Four consecutive attempts died on `Expecting value` before this
was spotted. Every example value must be concrete.

**Name the valid alternatives in every error.** `unknown role "action"` left the
model guessing again; `unknown role "action" — use one of: ink, muted, ...` is
self-correcting. Errors here are fed straight back as the next prompt.

**Thinking is billed against `max_output_tokens`** on Gemini 3.x. Unbounded
thinking truncated specs mid-string at ~1500 characters. `ThinkingConfig(LOW)`.

**Parse with `raw_decode`, not `loads`** — the model sometimes appends a second
document, and `Extra data` would discard a perfectly good first object.

## Tooling

**`genai.Client` must be long-lived.** Constructing one inline per call let it be
finalised while its own request was in flight: *"Cannot send a request, as the
client has been closed"* on every key.

**Playwright `full_page` on a bare `.svg` hangs** until the 30s screenshot
timeout — an SVG loaded as the document root has no layout box. Wrap it in an
HTML page and match the viewport to the drawing.

**`print()` is block-buffered when redirected**, so a backgrounded run's stdout
appears only at exit while its stderr logs stream. Use `PYTHONUNBUFFERED=1` when
watching a long run's progress.

## Found while going from 12 glyphs to 50

**An alias can silently STEAL another glyph's name.** `resolveGlyph` reads a flat
`INDEX` built by iterating the registry, so a collision does not throw — the
later entry wins and one glyph becomes unreachable by its own name. Real case:
`earth_layers` carried the alias `"earth"`, and adding an `earth` globe made
which one you got depend on key order in the registry object literal.

> `glyphs.test.ts` now fails on any alias claimed twice, or on an alias that
> shadows another glyph's canonical name.

**Do not write class-name aliases.** `"simple machine"` fits the lever, the
pulley, the ramp and the screw equally. Part resolution rejects ambiguity by
design; glyph resolution does NOT — it just picks. So an alias that names a
category is an arbitrary answer waiting to happen.

**An anchor can point at nothing, forever.** `water_cycle` promised
`collection` and drew no lake: the leader line ended in blank cream below the
mountain. It shipped in the original twelve and nothing caught it, because the
board contract only checks the ART, and the art was fine.

> Anchors are now checked against item bounding boxes (`±6px`). Loose on
> purpose — the failure worth catching is an anchor left behind when its part
> moved, not a few pixels of drift.

**Catmull-Rom overshoot scales with the LONGEST HOP, not the point count.** The
tooth's gum had six points and still threw a control point 37px outside the box,
because one hop along its bottom edge was 220px. Points where the shape turns
are not enough; there have to be points where it is merely long.

**Filled spheres at true relative radii read as a heap.** The NaCl lattice drawn
close-packed — 27 balls at real ionic radii — loses the alternation, the cubic
symmetry and the repeat into one green mass. Ball-and-STICK trades a fact nobody
reads off the picture for the three that are its entire point.

**Bond ordering is per-bond, not per-pass.** Drawing every bond first and then
the balls far-to-near is a subtler version of the same heap: a far ball paints
over bonds nearer than it is. Emit each bond immediately before the NEARER of
its two endpoints.

**A cross-section's plumbing must sit where it belongs relative to ground.** The
volcano's magma chamber straddled the ground line and read as a plinth the
mountain was standing on. Wholly below it, the same ellipse reads as rock.

## Found while going from 50 glyphs to 120

**A spec glyph's `build()` handed back the SAME array every call.** `specToGlyph`
closed over one `items` array and returned it directly, but `compileFigure`
*appends* its leader lines, anchor dots and gutter text to whatever a glyph
returns. So the first render wrote its labels into the glyph, the second render
found them already there and added its own on top, and by the third the figure
carried three stacked label sets on every anchor. Hand-authored glyphs never hit
this because their `build()` constructs a fresh array each time.

> `build: () => items.slice()`. The symptom is invisible in isolation: any test
> that compiles a glyph only ONCE passes. It only appeared because
> `glyphs.test.ts` compiles each glyph twice.

**`jet_engine` was the test suite's stand-in for "art we do not have".** Adding
the glyph turned two passing assertions into failures that had nothing to do
with the drawing. The placeholder is now `flux_capacitor` — a name chosen
because nobody will ever draw it.

**Prefer ops with an EXACT bounding box near an edge.** `rect`, `circle`,
`ellipse`, `line`, `poly` and `lobe` bound exactly to the numbers you write, so
they can sit flush against the box. `blob`, `curve` (Catmull-Rom) and `tube`
(rounded caps) all reach past their points, so they need real margin — roughly
`longest_hop / 6` for the splines and `width / 2` for a tube's caps.

**A `wedge` or `arc` is bounded by the axis extremes its sweep CROSSES**, not by
its endpoints. `arc(cx, cy, r, 50, 130)` crosses 90 degrees, so its box reaches
`cx + r` even though neither endpoint does. Sweeping past 0/90/180/270 costs a
full radius in that direction.
