"""Names of the stock glyphs the board can draw.

A glyph is code-owned art: the model picks one by NAME and says which parts to
label, and the frontend owns every coordinate. That is the only way a picture
like an anatomical heart is possible at all — it is ~17 primitives, far past
what a model places correctly by hand and past the token budget besides.

This list is the contract between the prompt and the board. It is duplicated in
``frontend/src/board/glyphs/registry.ts`` because the two run in different
languages; ``backend/tests/test_glyph_sync.py`` fails if they drift. Offering a
name the board cannot draw is worse than offering nothing: the model would pick
it and the diagram would silently vanish.

Only NAMES live here. Part names are resolved against the real anchor table in
``frontend/src/board/glyphs``, which is the only place that knows where the
anchors actually are — duplicating them into Python would just be a second
thing to keep in sync.
"""

import contextlib
import contextvars
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Iterator

GLYPH_NAMES: tuple[str, ...] = (
    "airfoil", "alveolus", "amino_acid", "ammonia", "amoeba", "angle_types",
    "animal_cell", "antibody", "artery_vein", "atmosphere_layers", "atom", "atp",
    "bacteriophage", "bacterium", "battery", "benzene", "blood_cells", "brain",
    "butterfly_life_cycle", "calvin_cycle", "camera", "carbon_cycle",
    "carbon_dioxide", "cell_cycle", "cell_membrane", "chloroplast",
    "chromatography", "chromosome", "circle_parts", "circuit",
    "circulatory_system", "comet", "concave_mirror", "cone", "coordinate_plane",
    "covalent_bond", "crystal_lattice", "cube", "cylinder", "digestive_system",
    "distillation", "dna", "dna_replication", "ear", "earth", "earth_layers",
    "electrolysis", "electromagnet", "electron_transport_chain", "em_spectrum",
    "endocrine_system", "endoplasmic_reticulum", "energy_pyramid", "enzyme",
    "eye", "female_reproductive_system", "filtration", "flower", "food_chain",
    "four_stroke_engine", "galaxy", "gear_train", "generator", "glycolysis",
    "golgi_apparatus", "greenhouse_effect", "heart", "heat_transfer",
    "hydraulic_press", "inclined_plane", "ionic_bond", "jet_engine", "kidney",
    "krebs_cycle", "leaf", "lens", "lever", "logic_gate", "long_bone", "lungs",
    "magnet", "male_reproductive_system", "meiosis", "menstrual_cycle",
    "methane", "microscope", "mitochondrion", "mitosis", "moon_phases", "motor",
    "mushroom", "nephron", "neuron", "nitrogen_cycle", "nucleus", "number_line",
    "osmosis", "parallel_circuit", "paramecium", "pedigree_chart", "pendulum",
    "periodic_table", "periscope", "ph_scale", "photosynthesis", "plant_cell",
    "plate_tectonics", "pollination", "prism", "pulley", "recombinant_dna",
    "reflex_arc", "ribosome", "right_triangle", "rock_cycle", "rocket",
    "root_system", "sarcomere", "seed", "skeleton", "skin", "soil_profile",
    "solar_eclipse", "solar_system", "sphere", "spinal_cord", "spring",
    "star_life_cycle", "states_of_matter", "steam_turbine", "stomata", "synapse",
    "synovial_joint", "thermometer", "tides", "tooth",
    "total_internal_reflection", "transcription", "transformer", "translation",
    "triangle_types", "triglyceride", "truss_bridge", "vascular_bundle",
    "venn_diagram", "virus", "volcano", "water_cycle", "water_molecule", "wave",
    "wheel_and_axle", "wind_turbine",
)


# Grouped for the PROMPT only. A hundred-plus names in one alphabetical run is a list the
# model has to read to the end before it knows whether the art exists; grouped
# by subject it can jump straight to the right shelf, which is the difference
# between picking `mitochondrion` and hand-drawing one out of eight primitives.
#
# GLYPH_NAMES above stays the flat, sorted contract with the board — this is a
# presentation of it, and test_glyph_sync.py fails if the two ever disagree.
GLYPH_GROUPS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("human body", (
        "alveolus", "antibody", "artery_vein", "blood_cells", "brain",
        "circulatory_system", "digestive_system", "ear", "endocrine_system", "eye",
        "female_reproductive_system", "heart", "kidney", "long_bone", "lungs",
        "male_reproductive_system", "menstrual_cycle", "nephron", "neuron",
        "reflex_arc", "sarcomere", "skeleton", "skin", "spinal_cord", "synapse",
        "synovial_joint", "tooth",
    )),
    ("life & cells", (
        "amoeba", "animal_cell", "bacteriophage", "bacterium", "butterfly_life_cycle",
        "cell_cycle", "cell_membrane", "chloroplast", "chromosome",
        "endoplasmic_reticulum", "energy_pyramid", "enzyme", "flower", "food_chain",
        "golgi_apparatus", "leaf", "meiosis", "mitochondrion", "mitosis", "mushroom",
        "nucleus", "osmosis", "paramecium", "photosynthesis", "plant_cell",
        "pollination", "ribosome", "root_system", "seed", "stomata",
        "vascular_bundle", "virus",
    )),
    ("biomolecules & genetics", (
        "amino_acid", "atp", "dna", "dna_replication", "pedigree_chart",
        "recombinant_dna", "transcription", "translation", "triglyceride",
    )),
    ("metabolism", (
        "calvin_cycle", "electron_transport_chain", "glycolysis", "krebs_cycle",
    )),
    ("chemistry", (
        "ammonia", "benzene", "carbon_dioxide", "chromatography", "covalent_bond",
        "crystal_lattice", "distillation", "electrolysis", "filtration", "ionic_bond",
        "methane", "periodic_table", "ph_scale", "states_of_matter", "water_molecule",
    )),
    ("physics", (
        "atom", "battery", "circuit", "concave_mirror", "electromagnet", "em_spectrum",
        "generator", "heat_transfer", "hydraulic_press", "inclined_plane", "lens",
        "lever", "logic_gate", "magnet", "motor", "parallel_circuit", "pendulum",
        "periscope", "prism", "pulley", "spring", "thermometer",
        "total_internal_reflection", "transformer", "wave", "wheel_and_axle",
    )),
    ("earth & space", (
        "atmosphere_layers", "carbon_cycle", "comet", "earth", "earth_layers",
        "galaxy", "greenhouse_effect", "moon_phases", "nitrogen_cycle",
        "plate_tectonics", "rock_cycle", "soil_profile", "solar_eclipse",
        "solar_system", "star_life_cycle", "tides", "volcano", "water_cycle",
    )),
    ("machines", (
        "airfoil", "camera", "four_stroke_engine", "gear_train", "jet_engine",
        "microscope", "rocket", "steam_turbine", "truss_bridge", "wind_turbine",
    )),
    ("maths", (
        "angle_types", "circle_parts", "cone", "coordinate_plane", "cube", "cylinder",
        "number_line", "right_triangle", "sphere", "triangle_types", "venn_diagram",
    )),
)

GLYPH_CATALOGUE: str = "\n".join(
    f"  {label}: " + ", ".join(names) for label, names in GLYPH_GROUPS
)


def _key(name: object) -> str | None:
    if not isinstance(name, str):
        return None
    key = name.strip().lower().replace(" ", "_").replace("-", "_").replace("/", "_")
    return key or None


# ── Runtime glyphs ────────────────────────────────────────────────────────
#
# Art the board did not ship with: specs synthesised on demand, checked by the
# vision critic, and stored in Mongo (see backend/glyph_store.py). They live
# here rather than in the store because this module is the one place that
# answers "can we draw it?", and the answer has to be the same for both tiers.
#
# Unlike GLYPH_NAMES these are NOT in the prompt catalogue, and they must not be.
# LESSON_FINGERPRINT hashes the prompt into every cache key at import time, so a
# catalogue that grew after startup would put two different prompts behind one
# key — cached lessons served as if they came from a prompt that never wrote
# them. They do not need advertising anyway: the prompt already tells the model
# to name an object that is NOT in the list and send a fallback drawing, which
# is how the demand got recorded in the first place. The name it writes then
# resolves here, and the spec travels to the board inside the lesson.
_RUNTIME: dict[str, dict] = {}

# alias key -> canonical runtime key. The synthesis brief already produces "the
# alternative names a student might type", and without them the library only
# answers to the one phrasing that happened to miss first: a lesson asking for
# `cvt` and a lesson asking for `continuously_variable_transmission` would each
# pay for their own drawing of the same object. That is the exact cost this
# whole subsystem exists to remove.
_RUNTIME_ALIASES: dict[str, str] = {}


def register_runtime_glyph(name: object, spec: dict) -> str | None:
    """Make a synthesised spec resolvable. Returns the key, or None if unusable.

    A name that collides with shipped art is REFUSED rather than overriding it:
    hand-authored glyphs are reviewed, and letting a generated one shadow
    `heart` would swap a known-good picture for an unvetted one with nothing in
    the logs to say it happened.

    The spec's own aliases are registered too, under the same rule and one more:
    an alias may not take a name that any glyph — shipped or runtime — already
    answers to. An alias is a guess by the model that wrote the brief, and a
    guess must never be able to repoint an established name.
    """
    key = _key(name)
    if not key or not isinstance(spec, dict):
        return None
    if key in GLYPH_NAMES:
        return None
    _RUNTIME[key] = spec
    # A previously-registered alias may now be a real glyph; the real one wins.
    _RUNTIME_ALIASES.pop(key, None)
    for alias in spec.get("aliases") or ():
        alias_key = _key(alias)
        if not alias_key or alias_key in GLYPH_NAMES or alias_key in _RUNTIME:
            continue
        _RUNTIME_ALIASES.setdefault(alias_key, key)
    return key


def forget_runtime_glyph(name: object) -> None:
    """Drop a runtime glyph — used when an admin rejects one."""
    key = _key(name)
    if not key:
        return
    _RUNTIME.pop(key, None)
    for alias, target in [(a, t) for a, t in _RUNTIME_ALIASES.items() if t == key]:
        del _RUNTIME_ALIASES[alias]


def runtime_spec(name: object) -> dict | None:
    """The spec for a runtime glyph, or None. Cheap enough for the hot path."""
    key = _key(name)
    if not key:
        return None
    if key not in _RUNTIME:
        key = _RUNTIME_ALIASES.get(key, key)
    return _RUNTIME.get(key)


def runtime_glyph_names() -> tuple[str, ...]:
    return tuple(sorted(_RUNTIME))


def runtime_glyph_aliases() -> dict[str, str]:
    return dict(_RUNTIME_ALIASES)


def clear_runtime_glyphs() -> None:
    _RUNTIME.clear()
    _RUNTIME_ALIASES.clear()


def canonical_glyph(name: object) -> str | None:
    """Normalize a model-written glyph name, or None if we cannot draw it.

    Returns the CANONICAL name, so a lesson that asked by alias is stored,
    cached and sent to the board under the one name the art is filed under.
    """
    key = _key(name)
    if key is None:
        return None
    if key in GLYPH_NAMES or key in _RUNTIME:
        return key
    return _RUNTIME_ALIASES.get(key)


# ── Demand ────────────────────────────────────────────────────────────────
#
# A glyph name the model asked for and we could not draw is the only honest
# signal for what art to make next: it is a real lesson, on a real topic, that
# wanted a picture of that exact object.
#
# Collected through a ContextVar because the place that notices (a synchronous
# normalizer, several frames deep inside pydantic validation) is nowhere near
# the place that can act on it (an async request handler with a queue). Passing
# a sink down through every normalizer signature would touch a dozen functions
# to carry one list.
_MISSES: contextvars.ContextVar[list[str] | None] = contextvars.ContextVar(
    "glyph_misses", default=None,
)


@contextlib.contextmanager
def collect_glyph_misses() -> "Iterator[list[str]]":
    """Collect the glyph names this block of work asked for and could not draw.

    The list is live: read it after the body finishes. Nesting is safe — the
    inner scope collects its own and the token restores the outer one.
    """
    sink: list[str] = []
    token = _MISSES.set(sink)
    try:
        yield sink
    finally:
        _MISSES.reset(token)


def note_glyph_miss(name: object) -> None:
    """Record that `name` was wanted and is not drawable. No-op outside a scope."""
    sink = _MISSES.get()
    if sink is None:
        return
    wanted = (name or "").strip() if isinstance(name, str) else ""
    if wanted and wanted not in sink:
        sink.append(wanted)


def canonical_part(name: object) -> str | None:
    """Normalize a model-written part name to a snake_case anchor key.

    Deliberately not validated here: the frontend holds the anchor table and
    resolves the name against it, matching loosely enough that "aortic arch"
    finds `aorta`. Rejecting names in two places would only mean the stricter
    one silently wins.
    """
    return _key(name)
