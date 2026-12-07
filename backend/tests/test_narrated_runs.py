"""A dry run inside a lesson is told by the teacher, one step per line.

A run dropped into an ordinary lesson step loops on its own clock while the
teacher talks about something else, and the scene often moves on before it is
half done. So a run gets a scene of its own: each lesson step's narration is
one step's sentence and a ``play`` directive walks the board into that step.
"""

import asyncio

import pytest

from backend import live_glyph, live_trace, trace_concept, trace_library
from backend.tests.test_trace_concept import FDE


@pytest.fixture(autouse=True)
def _figures_saved_to_tmp(monkeypatch, tmp_path):
    from backend import config
    monkeypatch.setattr(config, "LIVE_FIGURE_DIR", str(tmp_path / "figures"))


def _lesson() -> dict:
    """Three scenes, two steps each, no figure."""
    texts = {0: ("What it is", "A forward deployed engineer works inside a customer team."),
             1: ("The duties", "They write production code and gather feedback."),
             2: ("A day on site", "Here is a day at a logistics company.")}
    steps = []
    for scene, (title, said) in texts.items():
        for n in range(2):
            steps.append({"narration": f"{said} ({n})", "scene": scene, "scene_title": title, "draws": [],
                          "blocks": [{"block": "para", "text": said}]})
    return {"title": "FDE", "scene_count": 3, "steps": steps}


def _concept() -> dict:
    spec, problems = live_trace.check_trace_spec(trace_concept.explain(FDE))
    assert problems == []
    spec["_rank"] = 2.0
    return spec


def _draw(monkeypatch, spec: dict) -> list:
    calls = []

    async def fake(subject, topic, labels, *, deadline, steps=None):
        calls.append(subject)
        return spec

    monkeypatch.setattr(live_glyph, "draw_live", fake)
    return calls


def test_an_auto_run_becomes_a_scene_the_teacher_narrates(monkeypatch):
    lesson = _lesson()
    spec = _concept()
    _draw(monkeypatch, spec)
    assert asyncio.run(live_glyph.attach_live_glyphs(lesson, "what is a forward deployed engineer")) == 1

    told = [s for s in lesson["steps"] if s.get("animate")]
    run = spec["steps"]
    assert len(told) == len(run) <= live_glyph.NARRATED_MOST_STEPS
    # The voice says exactly what the board shows, step by step.
    assert [s["narration"] for s in told] == [r["say"] for r in run]
    assert [s["animate"] for s in told] == [{"mode": "play", "state": f"step_{k}"} for k in range(1, len(run) + 1)]
    # The run is drawn on the first of them, and nowhere else.
    blocks = [b for s in lesson["steps"] for b in s["blocks"] if b["block"] == "diagram"]
    assert len(blocks) == 1 and told[0]["blocks"] == blocks
    assert blocks[0]["glyph_spec"]["kind"] == "trace"
    assert all(not k.startswith("_") for k in blocks[0]["glyph_spec"])


def test_the_run_follows_the_scene_it_belongs_to_and_later_scenes_move_up(monkeypatch):
    lesson = _lesson()
    _draw(monkeypatch, _concept())
    asyncio.run(live_glyph.attach_live_glyphs(lesson, "fde"))
    scenes = [s["scene"] for s in lesson["steps"]]
    assert scenes == sorted(scenes)                          # still in order
    told = {s["scene"] for s in lesson["steps"] if s.get("animate")}
    assert len(told) == 1
    (new,) = told
    # Every scene the lesson had is still there, shifted past the new one.
    titles = {s["scene"]: s["scene_title"] for s in lesson["steps"]}
    assert titles[new] == "Forward Deployed Engineer"
    assert [titles[k] for k in sorted(titles) if k != new] == ["What it is", "The duties", "A day on site"]
    assert lesson["scene_count"] == 4 == len(titles)


def test_a_long_run_is_told_two_steps_per_line(monkeypatch):
    lesson = _lesson()
    spec = _concept()
    spec["steps"] = (spec["steps"] * 3)[:40]
    _draw(monkeypatch, spec)
    asyncio.run(live_glyph.attach_live_glyphs(lesson, "fde"))
    told = [s for s in lesson["steps"] if s.get("animate")]
    assert len(told) <= live_glyph.NARRATED_MOST_STEPS
    assert told[-1]["animate"]["state"] == "step_40"
    assert told[0]["narration"] == f'{spec["steps"][0]["say"]} {spec["steps"][1]["say"]}'.strip()


def test_a_figure_the_lesson_asked_for_that_came_back_as_a_run_is_moved_into_its_own_scene(monkeypatch):
    lesson = _lesson()
    asked = {"block": "diagram", "kind": "figure", "caption": "Bubble sort", "glyph_wanted": "bubble_sort",
             "items": [], "labels": []}
    lesson["steps"][2]["blocks"].append(asked)              # scene 1
    run, problems = live_trace.check_trace_spec(trace_library.match("bubble sort"))
    assert run is not None
    _draw(monkeypatch, run)
    assert asyncio.run(live_glyph.attach_live_glyphs(lesson, "sorting")) == 1
    assert asked not in lesson["steps"][2]["blocks"]
    told = [i for i, s in enumerate(lesson["steps"]) if s.get("animate")]
    assert lesson["steps"][told[0]]["blocks"] == [asked]
    assert lesson["steps"][told[0]]["scene"] == 2           # right after the scene that asked for it
    assert lesson["steps"][told[-1] + 1]["scene_title"] == "A day on site"


def test_a_moving_figure_still_goes_in_place(monkeypatch):
    from backend.tests.test_live_glyph import AUTO
    spec, _ = live_glyph.check_live_spec(dict(AUTO), "bicycle pump")
    _draw(monkeypatch, spec)
    lesson = _lesson()
    asyncio.run(live_glyph.attach_live_glyphs(lesson, "pumps"))
    assert not any(s.get("animate") for s in lesson["steps"])
    assert lesson["scene_count"] == 3


# ── Several runs in one lesson, chosen by one call that read the lesson ────

def test_the_voice_says_the_steps_so_the_board_does_not_write_them(monkeypatch):
    lesson = _lesson()
    _draw(monkeypatch, _concept())
    asyncio.run(live_glyph.attach_live_glyphs(lesson, "fde"))
    (block,) = [b for s in lesson["steps"] for b in s["blocks"] if b["block"] == "diagram"]
    assert block["glyph_spec"]["narrated"] is True


def _fraction(step: int) -> dict:
    from backend import trace_tools
    spec, _ = live_trace.check_trace_spec(trace_tools.call("fraction", {"operation": "add", "a": "1/2", "b": "1/3"}))
    spec["_rank"], spec["_step"] = 2.0, step
    return spec


def test_each_run_is_told_after_the_step_it_was_chosen_for(monkeypatch):
    lesson = _lesson()
    first = _concept()
    first["_step"] = 1                      # scene 0
    first["_more"] = [_fraction(4)]         # scene 2
    _draw(monkeypatch, first)
    assert asyncio.run(live_glyph.attach_live_glyphs(lesson, "fde")) == 2

    scenes = [s["scene"] for s in lesson["steps"]]
    assert scenes == sorted(scenes) and lesson["scene_count"] == 5
    titles = [t for t, _ in __import__("itertools").groupby(s["scene_title"] for s in lesson["steps"])]
    assert titles[0] == "What it is" and titles[2] == "The duties" and titles[3] == "A day on site"
    assert titles[1] == "Forward Deployed Engineer" and len(titles) == 5
    runs = [b for s in lesson["steps"] for b in s["blocks"] if b["block"] == "diagram"]
    assert len(runs) == 2 and all(b["glyph_spec"]["narrated"] for b in runs)
    assert all("_more" not in b["glyph_spec"] and "_step" not in b["glyph_spec"] for b in runs)
    # Each run's own steps drive only its own scene.
    for scene in (1, 4):
        told = [s for s in lesson["steps"] if s["scene"] == scene]
        assert all(s["animate"]["mode"] == "play" for s in told)
        assert told[0]["animate"]["state"] == "step_1"


def test_the_choosing_call_reads_the_lesson_and_may_pick_several(monkeypatch):
    lesson = _lesson()
    prompts = []

    async def fake_ask(prompt, deadline, *, quick=False):
        prompts.append(prompt)
        return {"animations": [
            {"tool": "fraction", "args": {"operation": "add", "a": "1/2", "b": "1/3"}, "step": 2},
            {"tool": "fraction", "args": {"operation": "add", "a": "1/2", "b": "1/3"}, "step": 2},   # said twice
            {"tool": "fraction", "args": {"operation": "multiply", "a": "2/3", "b": "3/4"}, "step": 5},
            {"tool": "no_such_tool", "args": {}},
        ]}

    monkeypatch.setattr(live_glyph, "_ask", fake_ask)
    import time
    spec, choice = asyncio.run(live_glyph._choose(None, "fractions", time.monotonic() + 60, lesson["steps"]))
    assert choice.tool == "fraction"
    assert spec["_step"] == 2 and [m["_step"] for m in spec["_more"]] == [5]
    # The lesson itself was in the prompt, step by step, under its scene titles.
    assert "step 3: They write production code" in prompts[0] and "[The duties]" in prompts[0]
    assert '"animations"' in prompts[0]

    # Asked on its own (the studio, a figure the lesson named) it stays one answer.
    prompts.clear()
    spec, _ = asyncio.run(live_glyph._choose("adding fractions", "fractions", time.monotonic() + 60))
    assert "_more" not in spec and "THE LESSON" not in prompts[0]


def test_inside_a_lesson_an_idea_is_not_defined_and_summed_up_all_over_again():
    alone, _ = live_trace.check_trace_spec(trace_concept.explain(FDE))
    inside, problems = live_trace.check_trace_spec(trace_concept.explain(live_glyph._for_lesson("concept", FDE)))
    assert inside is not None and not any("on top of each other" in p for p in problems)
    assert len(inside["steps"]) < len(alone["steps"])
    said = " ".join(s["say"] for s in inside["steps"])
    assert FDE["summary"] not in said
    # What only the board can show is all still there.
    heads = [s["set"]["head"] for s in inside["steps"] if "head" in (s.get("set") or {})]
    assert "Remember" not in heads and len(heads) >= 2
    # Other tools, and an idea with nothing but points, are left alone.
    assert live_glyph._for_lesson("sort", {"values": [3, 1]}) == {"values": [3, 1]}
    only_points = {"title": "X", "points": ["a | b", "c | d"]}
    assert live_glyph._for_lesson("concept", only_points) is only_points


# ── A worked example told in numbered steps is drawn as a flow ─────────────

def test_a_scene_told_in_numbered_steps_gets_a_flow_of_those_steps():
    from backend.lesson_generator import ensure_scene_diagram

    said = ["Let's walk through a concrete example: an FDE helping a retail client.",
            "Step 1 – Diagnose: The FDE instruments the point-of-sale system and gathers logs.",
            "Step 2 – Prototype: In a few hours the engineer writes a cached-response layer.",
            "Step 3 – Iterate: The client requests a fallback for edge cases.",
            "Step 4 – Deploy: The new feature becomes part of the product roadmap."]
    steps = [{"narration": n, "scene": 3, "scene_title": "Typical Workflow Example", "draws": [],
              "blocks": [{"block": "heading", "text": "A retail example"}] if i == 0 else []}
             for i, n in enumerate(said)]
    assert ensure_scene_diagram(steps, lesson_title="FDE", scene_titles=["Overview", "Typical Workflow Example"])
    (flow,) = [b for s in steps for b in s["blocks"] if b["block"] == "diagram"]
    assert flow["kind"] == "flow"
    assert [st["text"] for st in flow["stages"]] == ["Diagnose", "Prototype", "Iterate", "Deploy"]
    assert steps[0]["blocks"][1] is flow          # under the heading, before the steps are told

    # Two numbered lines are not a procedure: the scene keeps its roadmap.
    short = [{"narration": n, "scene": 1, "scene_title": "B", "draws": [], "blocks": []} for n in said[:3]]
    assert ensure_scene_diagram(short, lesson_title="FDE", scene_titles=["A", "B"])
    (other,) = [b for s in short for b in s["blocks"] if b["block"] == "diagram"]
    assert other["kind"] == "tree"


# ── A lesson that already has its picture still gets its procedures run ────

def _with_figure() -> dict:
    lesson = _lesson()
    lesson["steps"][0]["blocks"].append({"block": "diagram", "kind": "figure", "glyph": "pendulum",
                                         "caption": "Pendulum", "items": [], "labels": []})
    return lesson


def _asks(monkeypatch, answer: dict) -> list:
    prompts = []

    async def fake_ask(prompt, deadline, *, quick=False):
        prompts.append(prompt)
        return answer

    monkeypatch.setattr(live_glyph, "_ask", fake_ask)
    monkeypatch.setattr(live_glyph, "LIVE_GLYPH_TOOLS", True)     # off by default under test
    return prompts


def test_a_lesson_with_a_figure_gets_the_dry_run_of_what_it_works_out(monkeypatch):
    lesson = _with_figure()
    prompts = _asks(monkeypatch, {"tool": "fraction", "args": {"operation": "add", "a": "1/2", "b": "1/3"}, "step": 3})
    assert asyncio.run(live_glyph.attach_live_glyphs(lesson, "the pendulum")) == 1
    assert len(prompts) == 1                                   # one choosing call, no drawing call
    told = [s for s in lesson["steps"] if s.get("animate")]
    assert told and told[0]["scene"] == 2                       # after scene 1, where step 3 is
    assert lesson["steps"][0]["blocks"][-1]["glyph"] == "pendulum"   # the figure is untouched


def test_beside_a_figure_nothing_is_drawn_and_the_idea_is_not_explained_twice(monkeypatch):
    # The call says the topic is a thing to draw: the lesson has that already.
    lesson = _with_figure()
    prompts = _asks(monkeypatch, {"draw": "figure"})
    assert asyncio.run(live_glyph.attach_live_glyphs(lesson, "the pendulum")) == 0
    assert len(prompts) == 1 and lesson["scene_count"] == 3
    # An explainer in boxes would repeat what the figure shows.
    lesson = _with_figure()
    _asks(monkeypatch, {"tool": "concept", "args": FDE})
    assert asyncio.run(live_glyph.attach_live_glyphs(lesson, "the pendulum")) == 0
    assert not any(s.get("animate") for s in lesson["steps"])


# ── A run the board computes itself uses the lesson's own example ──────────

def _told(narrations: list[str]) -> dict:
    steps = [{"narration": n, "scene": i // 2, "scene_title": f"Scene {i // 2}", "draws": [], "blocks": []}
             for i, n in enumerate(narrations)]
    return {"title": "T", "scene_count": 1 + (len(steps) - 1) // 2, "steps": steps}


def test_the_board_balances_the_equation_the_teacher_balances():
    lesson = _told(["Atoms are never lost in a reaction.", "So both sides must count the same.",
                    "Let's balance the classic reaction: H₂ + O₂ → H₂O.", "Oxygen is unbalanced first."])
    spec = live_glyph._library_run(lesson, "balancing chemical equations")
    assert spec["_step"] == 2 and "H₂ + O₂" in spec["caption"]
    assert "2H₂ + O₂ → 2H₂O" in spec["steps"][-1]["say"]
    # Told after the scene that states it.
    assert live_glyph._tell_runs(lesson, spec, "balancing chemical equations") == 1
    told = [s for s in lesson["steps"] if s.get("animate")]
    assert told[0]["scene"] == 2 and lesson["steps"].index(told[0]) == 4


def test_numbers_scattered_through_prose_are_not_taken_for_an_example():
    stock = live_glyph._library_run(_told(["Binary search halves the list."]), "binary search algorithm")
    lesson = _told(["Binary search halves the list.",
                    "If we had looked for 31 instead, the first mid would be 27 (index 3). Since 31 > 27, low = 4."])
    spec = live_glyph._library_run(lesson, "binary search algorithm")
    assert "_step" not in spec and spec["caption"] == stock["caption"]
    # A written list is an example.
    lesson = _told(["Binary search halves the list.", "Search for 60 in 3, 12, 19, 27, 31, 45, 58, 60, 71."])
    spec = live_glyph._library_run(lesson, "binary search algorithm")
    assert spec.get("_step") == 1 and "60 in 3, 12" in spec["caption"] and "71" in spec["caption"]
    # A topic the library cannot run is left to the model.
    assert live_glyph._library_run(lesson, "what is a forward deployed engineer") is None


def test_a_search_that_would_hit_at_once_keeps_the_teachers_list_and_picks_a_better_target():
    lesson = _told(["Binary search halves the list.",
                    "Let's search for 27 in the sorted array [3, 12, 19, 27, 31, 45, 58]."])
    spec = live_glyph._library_run(lesson, "binary search algorithm")
    assert spec.get("_step") == 1
    assert spec["caption"].endswith("in 3, 12, 19, 27, 31, 45, 58") and " for 27 " not in spec["caption"]
    assert len(spec["steps"]) >= 5


# ── A diagram the teacher talks through stands there before the talk ───────

def _flow_scene(order: str) -> dict:
    flow = {"block": "diagram", "kind": "flow", "caption": "Balancing Process",
            "stages": [{"text": "List elements"}, {"text": "Add coefficients"}, {"text": "Verify"}]}
    said = ["Here is the recipe.", "First list each element present in the equation.",
            "Next, introduce coefficients before the formulas.", "Finally, verify that every count matches."]
    steps = [{"narration": n, "scene": 0, "scene_title": "Recipe", "draws": [],
              "blocks": [{"block": "heading", "text": "Recipe"}] if i == 0 else []} for i, n in enumerate(said)]
    steps[3 if order == "last" else 1]["blocks"].append(flow)
    steps.append({"narration": "A new scene.", "scene": 1, "scene_title": "Next", "draws": [], "blocks": []})
    return {"title": "T", "scene_count": 2, "steps": steps}


def test_a_flow_shown_after_its_stages_were_told_moves_to_the_front_of_its_scene():
    lesson = _flow_scene("last")
    assert live_glyph.lead_with_diagrams(lesson) == 1
    assert [b["block"] for b in lesson["steps"][0]["blocks"]] == ["heading", "diagram"]
    assert lesson["steps"][3]["blocks"] == []
    assert live_glyph.lead_with_diagrams(lesson) == 0           # and stays there


def test_a_flow_shown_before_its_stages_are_told_stays_where_the_lesson_put_it():
    lesson = _flow_scene("early")
    assert live_glyph.lead_with_diagrams(lesson) == 0
    assert any(b["block"] == "diagram" for b in lesson["steps"][1]["blocks"])


# ── A chain is not called a loop; a topic that names a stock figure gets it ─

def test_stages_that_do_not_come_round_again_are_told_as_a_chain():
    ww1 = {"title": "Causes of World War I", "definition": "Four forces created tension in Europe.",
           "cycle": ["Build arms: militarism raises fear", "Form pacts: alliances pull countries in",
                     "Seek colonies: imperialism spreads rivalry", "Stoke pride: nationalism fuels ambition"]}
    chain = trace_concept.explain(ww1)
    said = " ".join(s["say"] for s in chain["steps"])
    assert "back to" not in said and "loop" not in said
    assert not any({l["from"], l["to"]} == {chain["links"][0]["from"], chain["links"][-1]["to"]}
                   for l in chain["links"][1:-1])
    spec, problems = live_trace.check_trace_spec(chain)
    assert spec is not None and not any("on top of each other" in p for p in problems)
    # Said to loop, or told in words that come round again, it still closes.
    assert "back to Build arms" in " ".join(s["say"] for s in trace_concept.explain({**ww1, "loop": True})["steps"])
    looped = " ".join(s["say"] for s in trace_concept.explain(FDE)["steps"])
    assert ("back to" in looped) == bool(trace_concept._COMES_ROUND.search(str(FDE)))


def test_a_topic_that_names_a_library_figure_gets_it_without_a_model_call(monkeypatch):
    asked = _asks(monkeypatch, {"draw": "figure"})
    lesson = _lesson()
    lesson["steps"][2]["narration"] = "A simple pendulum is a weight on a string."
    assert asyncio.run(live_glyph.attach_live_glyphs(lesson, "simple pendulum and its time period")) == 1
    figures = [(i, b) for i, s in enumerate(lesson["steps"]) for b in s["blocks"] if b["block"] == "diagram"]
    assert [(i, b["glyph"]) for i, b in figures] == [(2, "pendulum")]
    assert len(asked) == 1          # only the cheap choosing call for procedures; nothing was drawn


def test_stages_the_lesson_already_draws_as_a_flow_are_not_told_again():
    bill = {"title": "Bill becomes a law", "definition": "A bill passes several stages before it is law.",
            "actors": ["Congress", "Committee", "Sponsor"],
            "flows": ["Sponsor -> Congress: the bill | A member introduces the bill.",
                      "Congress -> Committee: the draft | The committee reviews it."],
            "cycle": ["Idea: draft the bill", "Draft: committee review", "Vote: floor debate", "Signature: approval"]}
    steps = _lesson()["steps"]
    steps[1]["blocks"].append({"block": "diagram", "kind": "picture", "caption": "Bill's Path",
                               "tiles": [{"text": "Idea"}, {"text": "Draft"}, {"text": "Vote"}, {"text": "Signature"}]})
    trimmed = live_glyph._for_lesson("concept", bill, steps)
    assert "cycle" not in trimmed and trimmed["flows"] == bill["flows"]
    # A lesson that draws something else keeps the stages.
    assert "cycle" in live_glyph._for_lesson("concept", bill, _lesson()["steps"])
    # With nothing else to show, the stages are the run: they stay.
    only = {k: v for k, v in bill.items() if k not in ("actors", "flows")}
    assert "cycle" in live_glyph._for_lesson("concept", only, steps)


def test_a_worked_example_told_first_next_finally_gets_a_flow_of_what_is_done():
    from backend.lesson_generator import ensure_scene_diagram

    said = ["Let's calculate the kinetic energy of a 1500 kg car at 20 m/s.",
            "First, square the speed: 20 m/s × 20 m/s = 400.",
            "Next, multiply by the mass: 1500 kg × 400 = 600 000.",
            "Finally, apply the ½ factor: KE = ½ × 600 000 = 300 000 J."]
    steps = [{"narration": n, "scene": 2, "scene_title": "Worked Example", "draws": [],
              "blocks": [{"block": "heading", "text": "A car"}] if i == 0 else []} for i, n in enumerate(said)]
    assert ensure_scene_diagram(steps, lesson_title="KE", scene_titles=["Idea", "Worked Example"])
    (flow,) = [b for s in steps for b in s["blocks"] if b["block"] == "diagram"]
    assert flow["kind"] == "flow"
    assert [st["text"] for st in flow["stages"]] == ["Square the speed", "Multiply by the mass", "Apply the ½ factor"]


def test_a_drawing_that_does_not_come_in_time_is_replaced_by_the_run_left_for_it(monkeypatch):
    rivers = {"title": "How rivers form", "definition": "A river carries water from high ground to the sea.",
              "actors": ["River", "Land", "Sea"],
              "flows": ["Land -> River: rain and meltwater | Rain runs off the land into the river.",
                        "River -> Sea: water and silt | The river carries silt down to the sea."],
              "cycle": ["Source: a spring high up", "Upper course: fast and steep", "Lower course: wide and slow",
                        "Mouth: it meets the sea"], "loop": False}
    calls = []

    async def fake_ask(prompt, deadline, *, quick=False):
        calls.append(prompt)
        if len(calls) == 1:
            return {"draw": "figure", "else": {"tool": "concept", "args": rivers}}
        raise TimeoutError()                                   # the drawing never arrives

    monkeypatch.setattr(live_glyph, "_ask", fake_ask)
    monkeypatch.setattr(live_glyph, "LIVE_GLYPH_TOOLS", True)
    lesson = _lesson()
    assert asyncio.run(live_glyph.attach_live_glyphs(lesson, "how rivers form and shape the land")) == 1
    assert '"else"' in calls[0]                                # the choosing call was asked for one
    told = [s["narration"] for s in lesson["steps"] if s.get("animate")]
    assert any("Upper course" in n for n in told) and not any("back to" in n for n in told)

    # With Gemini out the drawing is not even tried: the run is told at once.
    calls.clear()
    monkeypatch.setattr(live_glyph, "_gemini_usable", lambda: False)
    lesson = _lesson()
    assert asyncio.run(live_glyph.attach_live_glyphs(lesson, "how rivers form and shape the land")) == 1
    assert len(calls) == 1


def test_paragraphs_that_open_with_their_own_label_make_the_scenes_map():
    from backend.lesson_generator import ensure_scene_diagram

    paras = ["Suppose inflation spikes to 6% while the target is 2%.",
             "Action: Raise the policy rate by 2 percentage points.",
             "Result: Borrowers cut back on big purchases and demand drops."]
    steps = [{"narration": p, "scene": 4, "scene_title": "Inflation Fight", "draws": [],
              "blocks": ([{"block": "heading", "text": "Inflation Fight"}] if i == 0 else []) + [{"block": "para", "text": p}]}
             for i, p in enumerate(paras)]
    assert ensure_scene_diagram(steps, lesson_title="Central bank", scene_titles=["Tools", "Inflation Fight"])
    (tree,) = [b for s in steps for b in s["blocks"] if b["block"] == "diagram"]
    assert tree["kind"] == "tree" and [b["text"] for b in tree["branches"]] == ["Action", "Result"]
    assert not any(b.get("role") == "highlight" for b in tree["branches"])      # not the roadmap


def test_a_scene_taught_under_several_headings_is_mapped_by_them():
    from backend.lesson_generator import ensure_scene_diagram

    heads = ["First tool: Policy rate", "Second tool: Open market", "Third tool: Reserves"]
    steps = [{"narration": f"{h}. It changes how much banks lend.", "scene": 1, "scene_title": "Policy Tools", "draws": [],
              "blocks": [{"block": "heading", "text": h}, {"block": "para", "text": "Banks respond to it."}]} for h in heads]
    assert ensure_scene_diagram(steps, lesson_title="Central bank", scene_titles=["Idea", "Policy Tools"])
    (tree,) = [b for s in steps for b in s["blocks"] if b["block"] == "diagram"]
    assert [b["text"] for b in tree["branches"]] == ["Policy rate", "Open market", "Reserves"]
    assert not any(b.get("role") == "highlight" for b in tree["branches"])


def test_two_steps_each_under_its_own_heading_are_a_flow():
    from backend.lesson_generator import ensure_scene_diagram

    steps = [
        {"narration": "First, isolate the term with x.", "scene": 1, "scene_title": "Method", "draws": [],
         "blocks": [{"block": "heading", "text": "Step 1: Isolate x"}, {"block": "bullet", "text": "Subtract 3 from both sides"}]},
        {"narration": "Second, undo the multiplication.", "scene": 1, "scene_title": "Method", "draws": [],
         "blocks": [{"block": "heading", "text": "Step 2: Divide"}, {"block": "bullet", "text": "Divide both sides by 2"}]},
    ]
    assert ensure_scene_diagram(steps, lesson_title="Equations", scene_titles=["Idea", "Method"])
    (flow,) = [b for s in steps for b in s["blocks"] if b["block"] == "diagram"]
    assert flow["kind"] == "flow" and [st["text"] for st in flow["stages"]] == ["Isolate x", "Divide"]
