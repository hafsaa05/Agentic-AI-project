"""Ideas explained as moving diagrams (backend/trace_concept).

The model writes only content; the layout is computed. So whatever it writes
(long labels, five actors, two flows each way between a pair, a big table)
the board must come out readable: no box on another, no label on another or
on a card, every sentence short enough to show, one scene on the board at a
time, and something moving in every scene.
"""

import random
import string

import pytest

from backend import live_trace, trace_concept as tc, trace_tools
from backend.trace_chemistry import _px

FDE = {
    "title": "Forward Deployed Engineer",
    "definition": "A forward deployed engineer (FDE) is a software engineer who works inside a customer's team to "
                  "make the company's product solve that customer's real problem. They write production code on "
                  "site, and carry what they learn back to the product team.",
    "actors": ["Customer team", "Forward Deployed Engineer", "Product team"],
    "flows": ["Customer team -> Forward Deployed Engineer: real problems and data | The customer shows the FDE "
              "their real problem.",
              "Forward Deployed Engineer -> Customer team: working solution | The FDE ships a working solution.",
              "FDE -> Product team: field feedback | What is missing goes back to the product team.",
              "Product team -> FDE: new features | The product team turns feedback into features."],
    "cycle": ["Embed: sit with the customer", "Discover: find the problem worth solving",
              "Build: write code on real data", "Deploy: put it into daily use", "Generalise: feed lessons back"],
    "compare": {"columns": ["FDE", "Software engineer", "Consultant"],
                "rows": ["Works at: customer site | company office | customer site",
                         "Writes code: yes, production | yes, product | rarely"]},
    "points": ["Engineer, not salesperson | An FDE ships code.", "Bridge to product | Lessons become features."],
    "summary": "An FDE is a builder placed at the customer.",
}


def _played(raw: dict) -> tuple[dict, list[dict]]:
    spec, problems = live_trace.check_trace_spec(raw)
    assert spec is not None, problems
    assert problems == [], problems
    assert spec["cols"] == tc.COLS and spec["rows"] <= 10
    assert all(len(s["say"]) <= 118 and "…" not in s["say"] for s in spec["steps"])
    return spec, live_trace.replay(spec)


def _notes_apart(spec: dict, frames: list[dict]) -> None:
    """No two visible labels overlap, measured as the board draws them."""
    kinds = {it["id"]: it["kind"] for it in spec["items"]}
    for frame in frames:
        notes = [(v["at"], v["text"]) for k, v in frame["items"].items()
                 if v["on"] and kinds[k] == "note" and v["text"].strip()]
        for i, (a, ta) in enumerate(notes):
            for b, tb in notes[i + 1:]:
                wide = (_px(ta) + _px(tb)) / 2 / 50
                assert not (abs(a[0] - b[0]) < wide and abs(a[1] - b[1]) < 0.4), (ta, tb, frame["say"])


def test_the_forward_deployed_engineer_plays_every_scene():
    spec, frames = _played(tc.explain(FDE))
    _notes_apart(spec, frames)
    heads = [f["items"]["head"]["text"] for f in frames]
    assert [h for n, h in enumerate(heads) if h and h != heads[n - 1]] == \
        ["What it is", "Who works with whom", "How the work runs", "How it differs", "Remember", "In short"]
    said = " ".join(s["say"] for s in spec["steps"])
    assert "The customer shows the FDE their real problem." in said
    assert "Then Discover: find the problem worth solving." in said


def test_one_scene_stands_on_the_board_at_a_time():
    spec, frames = _played(tc.explain(FDE))
    scene_of: dict[str, str] = {}
    for frame in frames:                       # which heading each card first appears under
        for k, v in frame["items"].items():
            if v["on"] and k.startswith("c"):
                scene_of.setdefault(k, frame["items"]["head"]["text"])
    for frame in frames:
        head = frame["items"]["head"]["text"]
        if head == "In short":
            head = "Remember"
        on = {scene_of[k] for k, v in frame["items"].items() if v["on"] and k.startswith("c")}
        assert on <= {head}, (head, on)


def test_what_passes_slides_from_the_sender_and_the_link_lights_up():
    spec, frames = _played(tc.explain(FDE))
    step = next(s for s in spec["steps"] if s["say"].startswith("The customer shows"))
    (label, stop), = step["move"].items()
    item = next(it for it in spec["items"] if it["id"] == label)
    assert item["text"] == "real problems and data" and item["at"] != stop
    texts = {it["id"]: it["text"] for it in spec["items"]}
    customer = next(k for k, t in texts.items() if t == "Customer team")
    fde = next(k for k, t in texts.items() if t == "Forward Deployed Engineer" and k != "c1")
    start = item["at"]
    near = lambda at, k: abs(at[0] - next(i for i in spec["items"] if i["id"] == k)["at"][0]) + \
        abs(at[1] - next(i for i in spec["items"] if i["id"] == k)["at"][1])
    assert near(start, customer) < near(stop, customer)            # it starts by the sender
    assert step["tint"][0][2] == "active" and set(step["tint"][0][:2]) == {customer, fde}


def _word(rng: random.Random, most: int) -> str:
    return "".join(rng.choice(string.ascii_lowercase) for _ in range(rng.randint(2, most)))


def _phrase(rng: random.Random, words: int, most: int = 9) -> str:
    return " ".join(_word(rng, most) for _ in range(rng.randint(1, words))).capitalize()


def test_whatever_a_model_writes_the_board_stays_readable():
    rng = random.Random(41)
    for _ in range(250):
        actors = [_phrase(rng, 4) for _ in range(rng.randint(2, 5))]
        flows = []
        for _ in range(rng.randint(1, 6)):
            a, b = rng.sample(actors, 2)
            flows.append(f"{a} -> {b}: {_phrase(rng, 5)} | {_phrase(rng, 25)}.")
        content = {"title": _phrase(rng, 6), "definition": ". ".join(_phrase(rng, 30) for _ in range(rng.randint(1, 4))),
                   "actors": actors, "flows": flows,
                   "cycle": [f"{_phrase(rng, 3)}: {_phrase(rng, 20)}" for _ in range(rng.randint(0, 6))],
                   "points": [f"{_phrase(rng, 5)} | {_phrase(rng, 20)}" for _ in range(rng.randint(0, 5))],
                   "summary": _phrase(rng, 30)}
        if rng.random() < 0.7:
            cols = rng.randint(2, 3)
            content["compare"] = {"columns": [_phrase(rng, 3) for _ in range(cols)],
                                  "rows": [f"{_phrase(rng, 3)}: " + " | ".join(_phrase(rng, 4) for _ in range(cols))
                                           for _ in range(rng.randint(1, 5))]}
        spec, frames = _played(tc.explain(content))
        _notes_apart(spec, frames)
        assert len(spec["steps"]) <= 40


def test_a_small_models_loose_writing_is_read():
    raw = tc.explain({"title": "Central bank",
                      "actors": [{"name": "Central bank"}, "Banks"],
                      "flows": [{"from": "central bank", "to": "banks", "label": "interest rate"},
                                "Banks -> Households: loans",          # a new actor, added
                                "Banks to Central bank: reserves"],
                      "cycle": "Watch prices; Set rate; Banks lend; Prices move",
                      "points": ["Keeps prices steady"]})
    spec, frames = _played(raw)
    texts = [it["text"] for it in spec["items"]]
    assert {"Central bank", "Banks", "Households", "interest rate", "loans", "reserves"} <= set(texts)
    assert {"Watch prices", "Set rate", "Banks lend", "Prices move"} <= set(texts)


def test_too_little_to_draw_says_what_to_add():
    with pytest.raises(tc.ConceptError, match="actors"):
        tc.explain({"title": "X", "definition": "Something."})
    with pytest.raises(trace_tools.ToolError, match="nothing to draw"):
        trace_tools.call("concept", {"title": "X"})


@pytest.mark.parametrize("text,most,want", [
    ("Forward Deployed Engineer (FDE)", 26, "Forward Deployed Engineer"),
    ("customer outcome and revenue", 17, "customer outcome"),
    ("Supercalifragilisticexpialidocious", 10, "Supercalif"),
    ("short", 10, "short"),
])
def test_labels_are_shortened_at_words_without_an_ellipsis(text, most, want):
    assert tc.clip(text, most) == want


def test_long_sentences_break_at_a_clause():
    parts = tc.sentences("A forward deployed engineer (FDE) is a software engineer who works inside a customer's "
                         "team to make the company's product solve that customer's real problem.")
    assert all(len(p) <= 118 for p in parts) and len(parts) == 2
    assert parts[0].endswith("customer's team —")           # the next step reads on from here
    assert parts[1].startswith("to make the company's product")


def test_the_chooser_offers_the_concept_tool_for_ideas():
    prompt = trace_tools.choose_prompt(None, "what is forward deployed engineer? explain in depth")
    assert '"concept"' in prompt and "what is a forward deployed engineer" in prompt
    raw = trace_tools.call("concept", trace_tools._BY_NAME["concept"].example[1])
    _played(raw)
