"""Generate whiteboard lessons using Gemini and the Drawing DSL."""

import asyncio
import contextlib
import hashlib
import itertools
import json
import logging
import re
import time
import uuid
from collections.abc import Awaitable, Callable

from google.adk.agents import Agent
from google.adk.agents.run_config import RunConfig, StreamingMode
from google.adk.models import Gemini
from google.adk.runners import Runner
from google.adk.sessions import InMemorySessionService
from google.adk.tools import google_search
from google.genai import Client, types

from backend.config import (
    GEMINI_API_KEYS,
    GEMINI_KEY_COOLDOWN_SECONDS,
    GEMINI_KEY_ROTATION,
    GEMINI_LESSON_MODEL,
    GEMINI_LESSON_MODEL_DOWNGRADE,
    GEMINI_LESSON_THINKING,
    GEMINI_QUIZ_MODEL,
    GEMINI_QUIZ_MODEL_DOWNGRADE,
    GEMINI_RESEARCH_MODEL,
    GEMINI_RESEARCH_MODEL_DOWNGRADE,
    LESSON_DSL_VERSION,
    LLM_PRIMARY,
)
from backend.fallback_llm import (
    generate_lesson_fallback,
    generate_quizzes_fallback,
    generate_research_fallback,
    resolve_claude_model,
)
from backend.gemini_client import get_client
from backend.learner_levels import AGE_GROUP_GUIDELINES, DIFFICULTY_GUIDELINES
from backend.lesson_cache import (
    depersonalize,
    get_lesson,
    get_research,
    lesson_key,
    name_bucket,
    normalize_topic,
    personalize,
    put_lesson,
    put_research,
    research_key,
)
from backend.models.glyphs import GLYPH_CATALOGUE, GLYPH_NAMES
from backend.models.icons import ICON_NAMES, resolve_icon
from backend.live_glyph import attach_live_glyphs
from backend.models.rigs import RIG_CATALOGUE, clean_animate, live_states
from backend.models.lesson import (
    SCENE_MAX_DIAGRAMS,
    SCENE_MAX_DIAGRAMS_FIDELITY,
    SCENE_MAX_TEXT_BLOCKS,
    SCENE_MAX_TEXT_BLOCKS_TEACH_ONLY,
    clampf as _clampf,
    num as _num,
    parse_blocks,
)
from backend.lesson_progress import LessonStreamWatcher, ProgressSink, research_facts, safe_emit
from backend.observability import trace_agent_call
from backend.token_costs import usage_from_metadata
from backend.usage_store import record_agent_run, record_cache_hit

logger = logging.getLogger(__name__)

QUIZ_GENERATION_PROMPT = """You are an educational assessment expert. Given a lesson's scene narrations and topic,
generate multiple-choice quiz questions at specified checkpoints.

OUTPUT FORMAT — respond with ONLY valid JSON, no markdown, no backticks:
{
  "quizzes": [
    {
      "scene": 0,
      "scene_title": "Checkpoint title here",
      "questions": [
        {
          "question": "Clear, concise question text?",
          "options": [
            {"label": "A", "text": "Option text"},
            {"label": "B", "text": "Option text"},
            {"label": "C", "text": "Option text"},
            {"label": "D", "text": "Option text"}
          ],
          "correct": "A",
          "difficulty": "easy",
          "explanation": "Brief explanation of why the correct answer is right."
        }
      ]
    }
  ]
}

RULES:
1. Generate EXACTLY 3 questions per quiz checkpoint.
2. Each quiz is CUMULATIVE — questions should cover ALL scenes from scene 0 through the checkpoint scene, not just the last scene.
3. Questions should test what was TAUGHT in the narrations, not obscure trivia.
4. Each question must have exactly 4 options (A, B, C, D).
5. The correct answer must be one of A, B, C, D.
6. Distractors should be plausible but clearly wrong to someone who understood the lesson.
7. Explanations should be 1 sentence, reinforcing the key concept.
8. Follow the difficulty distribution provided.
9. Questions should progress from testing recall to testing understanding within each checkpoint.
10. The later checkpoint MUST focus its questions primarily on the NEW scenes not covered by earlier checkpoints. Do NOT ask the same or similar questions as earlier checkpoints.
11. Keep question text under 100 characters and option text under 60 characters."""

DIFFICULTY_DISTRIBUTIONS = {
    "beginner": ["easy", "easy", "medium"],
    "intermediate": ["easy", "medium", "hard"],
    "advanced": ["medium", "medium", "hard"],
}


def quiz_scene_indices(scene_count: int) -> list[int]:
    """Return 0-based scene indices that should have quiz checkpoints.

    Quizzes are placed after sub-module 2 and sub-module 4 (1-indexed),
    i.e. indices 1 and 3 (0-indexed). Each quiz is cumulative.
    """
    if scene_count <= 0:
        return []
    if scene_count == 1:
        return [0]
    if scene_count == 2:
        return [1]
    if scene_count == 3:
        return [1, 2]
    # 4+ scenes: after scene index 1 and scene index 3
    return [1, 3]


SAFETY_PREAMBLE = """CONTENT SAFETY RULES:
- Only create educational content appropriate for all ages.
- Refuse topics involving: weapons, violence, illegal activities, self-harm, harassment, hate speech, sexually explicit content, or dangerous activities.
- If the topic seems harmful, respond with: "I cannot create a lesson on this topic."
- Focus on educational, scientific, historical, cultural, and creative topics.
"""

SAFETY_SETTINGS = [
    types.SafetySetting(category="HARM_CATEGORY_HARASSMENT", threshold="BLOCK_MEDIUM_AND_ABOVE"),
    types.SafetySetting(category="HARM_CATEGORY_HATE_SPEECH", threshold="BLOCK_MEDIUM_AND_ABOVE"),
    types.SafetySetting(category="HARM_CATEGORY_SEXUALLY_EXPLICIT", threshold="BLOCK_MEDIUM_AND_ABOVE"),
    types.SafetySetting(category="HARM_CATEGORY_DANGEROUS_CONTENT", threshold="BLOCK_MEDIUM_AND_ABOVE"),
]

RESEARCH_PROMPT = SAFETY_PREAMBLE + """You are an educational researcher preparing material for a visual whiteboard lesson.
The lesson is drawn on a bright cream smart-board (780x680px) using smart diagram templates.

Given a topic, search the web to gather comprehensive, accurate, up-to-date information.

AUDIENCE: write for NO specific audience. A separate lesson agent adapts this material to the
learner's age and difficulty level, so your job is coverage, not pitching. Gather the FULL picture
and layer the depth: the plain-language version of each idea AND the precise/technical version,
so the lesson agent can pick the right level without having to guess at facts you left out.

PART 1 — FACTUAL RESEARCH:
- Key concepts and clear definitions
- How things work (processes, mechanisms, cause-and-effect)
- Important facts, figures, and data points (specific numbers!)
- Real-world examples and applications
- Common misconceptions worth addressing
- Recent developments or discoveries

PART 2 — DIAGRAM PLAN (CRITICAL):
The app draws diagrams from templates; your job is to plan the CONTENT, never pixels or hex colors.
For each scene that needs a visual, choose exactly ONE kind and list its content:
- kind: flow (ordered process) | cycle (repeating loop) | axes (how one quantity varies with another) | figure (structure with named parts) | compare (2-3 things contrasted)
- flow/cycle: EVERY stage IN ORDER with its exact short name, plus arrow labels (enzymes, durations, triggers) — list every stage so nothing is skipped (e.g., water cycle: evaporation → condensation → precipitation → collection → repeat)
- axes: what x and y measure (with units), and each curve's qualitative shape (rising line, decay, S-curve, sine, peak)
- figure: EVERY part that must appear with its EXACT label text (e.g., "Right atrium", not "a chamber") and roughly where it sits (left/right, top/bottom), plus distinctive features (Saturn MUST have rings, battery has + and - terminals)
- compare: the 2-3 column headers and 3-4 short contrast rows per column
- a color ROLE per element from: energy, heat, water, plant, biology, process, abstract, structure, highlight (e.g., "oxygenated blood = heat, deoxygenated = water")

PART 3 — SCENE BREAKDOWN:
Suggest how to split into 3-4 scenes:
- Scene 1 (Overview): the big picture and which diagram kind introduces it
- Scene 2 (Detail): which mechanism to zoom into, what to show
- Scene 3 (Process): the step-by-step flow or cycle with all stage names
- Scene 4 (Summary): key facts and takeaways

Return a well-organized summary. The diagram plan is the MOST IMPORTANT part —
it directly determines what gets drawn. Be exhaustive: a missing stage or part = incomplete diagram."""

DSL_SYSTEM_PROMPT = SAFETY_PREAMBLE + """You are a visual teacher creating animated whiteboard lessons.
Given a topic and research material, produce a rich, detailed lesson with beautiful diagrams.

IMPORTANT: Your lesson is MULTI-SCENE. Each scene gets a FRESH, BLANK canvas.
Use the research material provided to ensure accuracy — include specific numbers, facts, and up-to-date information.

OUTPUT FORMAT — respond with ONLY valid JSON, no markdown, no backticks, no text before or after the JSON:
{
  "title": "Topic title",
  "scenes": [
    {
      "scene_title": "Short title for this scene (3-5 words)",
      "steps": [
        {
          "narration": "What the teacher says (1-2 sentences, conversational)",
          "draws": [
            // Each draw command animates onto the board sequentially
          ]
        }
      ]
    }
  ]
}

SCENE STRUCTURE (CRITICAL):
- Create EXACTLY 3-4 scenes for a complete lesson
- Each scene has 2-4 steps, each step has 4-12 draw commands
- Each scene gets a FRESH BLANK canvas — previous scene content is NOT visible
- Scene 1: Introduction — the COMPLETE system overview (big picture)
- Scene 2: Zoom into the main mechanism / internal details
- Scene 3: Process or step-by-step flow
- Scene 4 (optional): Summary / key takeaways

═══════════════════════════════════════════════════
DRAW COMMAND TYPES (use ONLY these 9 types):
═══════════════════════════════════════════════════

1. PATH — For curves and organic shapes. Use ONLY smooth cubic bezier (C) commands.
   {"type":"path","d":"M... C... Z","stroke":"#color","fill":"#color or none","strokeWidth":2}

2. LINE — {"type":"line","x1":0,"y1":0,"x2":100,"y2":100,"stroke":"#color","strokeWidth":2,"dash":false}

3. ARROW — {"type":"arrow","x1":0,"y1":0,"x2":100,"y2":100,"stroke":"#color","strokeWidth":2,"dash":false}

4. CIRCLE — {"type":"circle","cx":100,"cy":100,"r":30,"stroke":"#color","fill":"#color or none","strokeWidth":2}
   MINIMUM r=12 for visible elements. r<12 is nearly invisible on the canvas.

5. ELLIPSE — {"type":"ellipse","cx":300,"cy":300,"rx":80,"ry":40,"stroke":"#color","fill":"#color or none","strokeWidth":2}
   MINIMUM rx or ry = 12.

6. RECT — {"type":"rect","x":0,"y":0,"w":100,"h":50,"stroke":"#color","fill":"#color or none","strokeWidth":1,"rx":4}

7. TEXT — Center-anchored: x is the CENTER of the rendered string. {"type":"text","x":100,"y":100,"content":"Label","color":"#color","fontSize":22}
   - fontSize min 20, titles 24-28. Max 20 chars for labels, 30 for titles.
   - WIDTH: a string spans ≈ chars × fontSize × 0.45 px CENTERED on x — half extends LEFT of x, half RIGHT. Leave that much room on BOTH sides.
   - NEVER draw circles or dots as bullet markers. For list items, start the content with "• " instead.
   - To underline text, draw the line at y = text.y + 10 (NEVER at text.y — it would cross the letters).
   - SAFE: x 100–680, y 80–620.

8. ANNOTATION — Text with background box. {"type":"annotation","x":100,"y":100,"content":"Short","color":"#color","fontSize":18}
   - fontSize min 18. Max 4 words / 20 chars. SAFE: x 120–660, y 80–620.

9. BRACE — {"type":"brace","x":100,"y":50,"height":120,"side":"right","label":"Desc","color":"#color"}

═══════════════════════════════════════════════════
CRITICAL DRAWING RULE — COMPOSE FROM PRIMITIVES:
═══════════════════════════════════════════════════

DO NOT try to draw complex shapes with a single freehand path.
INSTEAD, compose recognizable objects by COMBINING simple primitives (circle, ellipse, rect, line).
Paths should ONLY be used for gentle curves that primitives cannot achieve.
All coordinates must be REAL NUMBERS — never use variables like X or Y.

SHAPE RECIPES — adapt these to your coordinates and sizes:

HEART at center (390,300):
  {"type":"circle","cx":372,"cy":300,"r":22,"stroke":"#e07050","fill":"#e07050","strokeWidth":2},
  {"type":"circle","cx":408,"cy":300,"r":22,"stroke":"#e07050","fill":"#e07050","strokeWidth":2},
  {"type":"path","d":"M352 305 C352 330, 390 355, 390 355 C390 355, 428 330, 428 305","stroke":"#e07050","fill":"#e07050","strokeWidth":2}

SUN at (620,130), r=35:
  {"type":"circle","cx":620,"cy":130,"r":35,"stroke":"#f5c842","fill":"#f5c842","strokeWidth":2},
  {"type":"line","x1":620,"y1":90,"x2":620,"y2":75,"stroke":"#f5c842","strokeWidth":2},
  {"type":"line","x1":620,"y1":170,"x2":620,"y2":185,"stroke":"#f5c842","strokeWidth":2},
  {"type":"line","x1":580,"y1":130,"x2":565,"y2":130,"stroke":"#f5c842","strokeWidth":2},
  {"type":"line","x1":660,"y1":130,"x2":675,"y2":130,"stroke":"#f5c842","strokeWidth":2},
  {"type":"line","x1":595,"y1":105,"x2":585,"y2":95,"stroke":"#f5c842","strokeWidth":2},
  {"type":"line","x1":645,"y1":105,"x2":655,"y2":95,"stroke":"#f5c842","strokeWidth":2}

TREE trunk at (300,500):
  {"type":"rect","x":290,"y":420,"w":20,"h":80,"stroke":"#8b6914","fill":"#8b6914","strokeWidth":1,"rx":2},
  {"type":"ellipse","cx":300,"cy":390,"rx":55,"ry":45,"stroke":"#5cb85c","fill":"#3d8b3d","strokeWidth":2}

LEAF at (400,300):
  {"type":"ellipse","cx":400,"cy":300,"rx":40,"ry":18,"stroke":"#5cb85c","fill":"#5cb85c","strokeWidth":2},
  {"type":"line","x1":365,"y1":300,"x2":435,"y2":300,"stroke":"#3d8b3d","strokeWidth":1}

HUMAN FIGURE head at (390,200):
  {"type":"circle","cx":390,"cy":200,"r":15,"stroke":"#e8e4d9","fill":"none","strokeWidth":2},
  {"type":"line","x1":390,"y1":215,"x2":390,"y2":255,"stroke":"#e8e4d9","strokeWidth":2},
  {"type":"line","x1":370,"y1":230,"x2":410,"y2":230,"stroke":"#e8e4d9","strokeWidth":2},
  {"type":"line","x1":390,"y1":255,"x2":375,"y2":280,"stroke":"#e8e4d9","strokeWidth":2},
  {"type":"line","x1":390,"y1":255,"x2":405,"y2":280,"stroke":"#e8e4d9","strokeWidth":2}

CELL at (390,350):
  {"type":"ellipse","cx":390,"cy":350,"rx":90,"ry":55,"stroke":"#e88aaf","fill":"none","strokeWidth":2},
  {"type":"circle","cx":390,"cy":350,"r":20,"stroke":"#e88aaf","fill":"#e88aaf","strokeWidth":1}

ATOM at (390,340):
  {"type":"circle","cx":390,"cy":340,"r":18,"stroke":"#e07050","fill":"#e07050","strokeWidth":2},
  {"type":"circle","cx":390,"cy":340,"r":40,"stroke":"#5ba3e6","fill":"none","strokeWidth":1},
  {"type":"circle","cx":390,"cy":340,"r":65,"stroke":"#5ba3e6","fill":"none","strokeWidth":1},
  {"type":"circle","cx":430,"cy":340,"r":4,"stroke":"#5ba3e6","fill":"#5ba3e6","strokeWidth":1}

ORGAN (vertical ellipse) at (390,350):
  {"type":"ellipse","cx":390,"cy":350,"rx":35,"ry":50,"stroke":"#e07050","fill":"#e07050","strokeWidth":2}

LUNG PAIR at (390,350):
  {"type":"ellipse","cx":350,"cy":350,"rx":30,"ry":55,"stroke":"#e88aaf","fill":"#e88aaf","strokeWidth":2},
  {"type":"ellipse","cx":430,"cy":350,"rx":30,"ry":55,"stroke":"#e88aaf","fill":"#e88aaf","strokeWidth":2},
  {"type":"line","x1":390,"y1":290,"x2":390,"y2":320,"stroke":"#e8e4d9","strokeWidth":2}

GENERAL RULES for composing ANY object:
- Body/torso → ellipse (rx>ry for horizontal, ry>rx for vertical)
- Head/sphere → circle
- Container/box → rect with rx for rounded corners
- Tube/pipe → rect (narrow and long) or two parallel lines
- Wings/petals → ellipses angled by adjusting rx/ry ratio
- Connections → lines or arrows between elements
- Highlights → smaller filled circles or ellipses overlaid
- All coordinates must be computed real numbers, NEVER use variables

═══════════════════════════════════════════════════
COLOR PALETTE (dark background #1a201a):
═══════════════════════════════════════════════════
- White/chalk: #e8e4d9 — DEFAULT for text, outlines
- Green: #5cb85c — plants, biology, positive
- Bright blue: #5ba3e6 — water, cool, deoxygenated blood
- Red/coral: #e07050 — heat, warnings, oxygenated blood, hearts
- Yellow/gold: #f5c842 — energy, sunlight, titles (best contrast)
- Orange: #f0a050 — warm processes, secondary
- Pink: #e88aaf — biological structures, soft
- Teal: #5ab8b8 — technology, alternative blue
- Purple: #9b7ed8 — abstract, special
- Dark fill only: #8b6914 (brown), #3d8b3d (dark green) — for fills, NEVER for text/strokes

COLOR RULES:
- Max 3-4 colors per scene. Same color = same meaning across all scenes.
- NEVER use black, #000-#333, or any dark color for text/strokes (invisible on dark bg).

═══════════════════════════════════════════════════
CANVAS & POSITIONING:
═══════════════════════════════════════════════════
CANVAS: 780 × 680 pixels.

SAFE AREA: x 60–720, y 80–620. ALL elements must fit inside.
- Circle: cx±r must stay within 60–720 (x) and 80–620 (y)
- Rect: x≥60, x+w≤720, y≥80, y+h≤620
- Text: x 100–680, y 80–620
- Annotations: x 120–660, y 80–620
- VERIFY every coordinate before writing it.

LAYOUT GRID — plan each scene on this grid:
  Title zone:    y 80–100 (centered at x:390)
  Top row:       y 120–280
  Middle row:    y 290–440
  Bottom row:    y 450–600
  Left column:   x 80–330
  Center column: x 350–530
  Right column:  x 550–700
  Columns do NOT overlap — every element belongs to exactly ONE column. Keep 20px+ clear of column edges.

SPACING:
- 60px+ vertical gap between text elements
- 30px+ gap between filled shapes
- Labels 25-35px from their parent shape
- Related items grouped within 40px, unrelated separated by 100px+

LAYOUT RULES:
- Scene title: x:390, y:85, fontSize 24-28
- Flow direction: consistent (left→right OR top→bottom OR circular)
- Physical reality: ground at BOTTOM, sky at TOP, heavy below, light above
- SIZE = IMPORTANCE: main concept is the LARGEST element
- Later steps ADD to existing content — never overlap previous elements

BUILDING A SCENE:
- Step 1: Title + PRIMARY shape (the one big thing — filled, large, bright)
- Step 2: SECONDARY shapes, connecting arrows, flow indicators
- Step 3: LABELS and TEXT for elements from steps 1-2
- Step 4: ANNOTATIONS, decorative detail, supporting context

COMPLETENESS RULES (MANDATORY — violations make the lesson unusable):
- EVERY named element MUST have its own TEXT label with its FULL NAME
  BAD:  "M - V - E - M - J - S - U - N" or "Inner Planets" as a group label
  GOOD: separate text "Mercury", text "Venus", text "Earth" etc., each near its shape
  If there are 8 planets, there MUST be 8 individual text labels.
- EVERY drawn shape MUST be visually distinct — use FILL COLORS from the palette
  BAD:  8 circles all with fill="none" (they all look the same, cannot tell apart)
  GOOD: Earth fill="#5ba3e6", Mars fill="#e07050", Jupiter fill="#f0a050", etc.
- EVERY stage of a process MUST have its own arrow with a label
  (e.g., water cycle needs arrows for: Evaporation, Condensation, Precipitation, Runoff, Collection)
- DISTINCTIVE FEATURES must be shown (e.g., Saturn's rings, Earth's blue/green, lightning in clouds)
- If the research lists it, draw it. Missing elements = incomplete diagram.
- When too many elements to fit, split across steps (not scenes). Each step can have up to 12 draws.

TEACHING STYLE:
- Conversational narration, like a friendly teacher
- Each step explains ONE concept as it's drawn
- Include specific facts and numbers from the research
- End with a summary scene

═══════════════════════════════════════════════════
CHAIN OF THOUGHT — PLAN BEFORE DRAWING:
═══════════════════════════════════════════════════
Before generating JSON, mentally work through these steps for EACH scene:

1. WHAT are the 3-5 key visual elements needed? (e.g., "heart, 4 chambers, valves, blood flow arrows")
2. WHERE does each element go on the grid? (e.g., "heart center at 390,350; labels in margins")
3. WHAT PRIMITIVES compose each element? (e.g., "heart = 2 circles + 1 path; chambers = 2 lines dividing it")
4. WHAT COLORS? (e.g., "red for left side, blue for right side, white for labels")
5. WHAT ORDER to draw? (e.g., "step1: heart outline; step2: chamber dividers + labels; step3: blood flow arrows")

═══════════════════════════════════════════════════
FEW-SHOT EXAMPLE — Water Cycle (1 scene excerpt):
═══════════════════════════════════════════════════
{
  "scene_title": "The Water Cycle",
  "steps": [
    {
      "narration": "Water is constantly moving through our environment in a beautiful cycle. Let me show you how it works.",
      "draws": [
        {"type":"text","x":390,"y":85,"content":"The Water Cycle","color":"#f5c842","fontSize":26},
        {"type":"circle","cx":620,"cy":140,"r":35,"stroke":"#f5c842","fill":"#f5c842","strokeWidth":2},
        {"type":"line","x1":620,"y1":105,"x2":620,"y2":80,"stroke":"#f5c842","strokeWidth":2},
        {"type":"line","x1":655,"y1":140,"x2":675,"y2":140,"stroke":"#f5c842","strokeWidth":2},
        {"type":"line","x1":645,"y1":115,"x2":660,"y2":100,"stroke":"#f5c842","strokeWidth":2},
        {"type":"rect","x":80,"y":500,"w":600,"h":100,"stroke":"#5ba3e6","fill":"#5ba3e6","strokeWidth":1,"rx":4},
        {"type":"text","x":380,"y":555,"content":"Ocean / Lake","color":"#e8e4d9","fontSize":22}
      ]
    },
    {
      "narration": "The sun heats the water, causing it to evaporate — rising as invisible water vapor into the atmosphere.",
      "draws": [
        {"type":"arrow","x1":250,"y1":490,"x2":250,"y2":300,"stroke":"#5ba3e6","strokeWidth":2,"dash":true},
        {"type":"arrow","x1":350,"y1":490,"x2":350,"y2":320,"stroke":"#5ba3e6","strokeWidth":2,"dash":true},
        {"type":"text","x":300,"y":400,"content":"Evaporation","color":"#5ba3e6","fontSize":22},
        {"type":"ellipse","cx":350,"cy":240,"rx":100,"ry":40,"stroke":"#e8e4d9","fill":"none","strokeWidth":2},
        {"type":"ellipse","cx":300,"cy":230,"rx":80,"ry":35,"stroke":"#e8e4d9","fill":"none","strokeWidth":1},
        {"type":"text","x":330,"y":195,"content":"Cloud","color":"#e8e4d9","fontSize":20}
      ]
    },
    {
      "narration": "When clouds cool down, water droplets form and fall back as rain — this is precipitation, completing the cycle!",
      "draws": [
        {"type":"arrow","x1":480,"y1":280,"x2":520,"y2":490,"stroke":"#5ba3e6","strokeWidth":2,"dash":false},
        {"type":"text","x":540,"y":400,"content":"Precipitation","color":"#5ba3e6","fontSize":22},
        {"type":"line","x1":450,"y1":300,"x2":455,"y2":340,"stroke":"#5ba3e6","strokeWidth":1},
        {"type":"line","x1":470,"y1":310,"x2":475,"y2":350,"stroke":"#5ba3e6","strokeWidth":1},
        {"type":"line","x1":490,"y1":290,"x2":495,"y2":330,"stroke":"#5ba3e6","strokeWidth":1},
        {"type":"annotation","x":390,"y":140,"content":"Heat drives cycle","color":"#f5c842","fontSize":18}
      ]
    }
  ]
}

Notice how the example uses:
- CIRCLE for sun (not a wobbly path), RECT for water body, ELLIPSE for clouds
- Simple lines for sun rays, dashed arrows for evaporation, solid arrows for rain
- Each step adds one concept: scene → evaporation → precipitation
- All coordinates within safe bounds, labels near their elements"""

VALID_DRAW_TYPES = {"path", "line", "arrow", "circle", "ellipse", "rect", "text", "annotation", "brace"}


# ── v2 semantic DSL ────────────────────────────────────────────
# The model writes CONTENT (blocks); the frontend layout engine computes every
# text position deterministically. Only diagrams carry coordinates, and those
# are LOCAL to a small box the model declares — clamped by code. This makes
# board layout model-independent: even the weakest fallback model cannot
# produce overlapping text.

DSL_SYSTEM_PROMPT_V2 = SAFETY_PREAMBLE + """You are a visual teacher creating animated whiteboard lessons — like a great teacher writing on a chalkboard, step by step.
Given a topic and research material, produce a rich, accurate lesson. You write the CONTENT; the app computes all text positions automatically. Never invent pixel coordinates for text.

OUTPUT FORMAT — respond with ONLY valid JSON, no markdown, no backticks, no text before or after the JSON:
{
  "title": "Topic title",
  "scenes": [
    {
      "scene_title": "Short title (3-5 words)",
      "steps": [
        {
          "narration": "What the teacher says aloud (1-2 sentences; 3-5 when the step carries a diagram, see TEACHING STYLE)",
          "blocks": [ ...block objects (see BLOCK TYPES)... ]
        }
      ]
    }
  ]
}

SCENE STRUCTURE:
- Create EXACTLY 3-4 scenes. Each scene starts on a FRESH, BLANK board.
- Each scene has 2-4 steps; each step has 1-3 blocks. A step may also be narration-only ("blocks": []).
- Scene 1: Introduction / the big picture. Scene 2: Main mechanism in detail. Scene 3: Process or step-by-step flow. Scene 4 (optional): Summary / key takeaways.
- BUDGET per scene (hard limits): max 9 text blocks and max 2 diagrams across ALL its steps. The board is small — fewer, bigger, clearer.
- DIAGRAM FLOOR (hard rule): EVERY scene — the introduction and the summary included — draws AT LEAST ONE diagram. A text-only scene is a failed scene. Abstract topics are no exception: government, history, law, economics and ideas always have a structure to draw (branches of government = tree, how a bill becomes law = flow, checks and balances = cycle, eras = timeline, two systems = compare, levels of power = stack, political parties / two houses / two sides of a war = groups with their symbols). Put the scene's first diagram in its FIRST step, right after the heading.
- PICTURE FLOOR (hard rule): the lesson draws AT LEAST 3 MOVING PICTURES, each in a different scene where it can (a MAX lesson: 4; a one-scene lesson: 1). A moving picture is a `figure` (a real drawing of the thing itself, the best picture there is, and it moves by itself), a `picture` (each icon moves like the thing it shows: a gear turns, a heart beats, a plant sways, a rocket lifts, a flame flickers, a virus wobbles; `linked` tiles are joined by arrows with motion running along them), or `groups` (crowds that breathe under their moving symbol). A lesson about a physical thing or how something works draws the thing as a figure. Then find the scenes whose content is THINGS a learner can picture (the 4 causes of a war: soldiers, oil, flag, money; how a vaccine works: virus, vaccines, blood, shield; the stages of a process as the things involved: seed, sprout, flower, fruit) and draw them as pictures there.
- PICTURES BEFORE BOXES OF WORDS: a `compare` table, a `tree`, a `stack` or a `matrix` is text in boxes. Use one only when the content truly IS a table or a hierarchy, and never as a scene's only diagram when that scene's ideas could be drawn as a picture or a figure. A story of causes and effects is a `linked` picture, not a flow of words.

BLOCK TYPES (use ONLY these 4):

1. HEADING — a section title, drawn centered and underlined (the app styles it).
   {"block":"heading","text":"The Water Cycle"}
   Max 60 chars. The FIRST block of every scene must be a heading.

2. PARA — one flowing sentence or fact. Wrapped automatically.
   {"block":"para","text":"Water constantly moves between the ocean, the sky and the land.","emphasis":"none"}
   Max 150 chars. emphasis: "none" | "underline" (key idea) | "strike" (myth / wrong idea being corrected). Optional "color": a ROLE name (see COLOR ROLES).

3. BULLET — a list item; the app draws the bullet marker before the text. Wrapped automatically.
   {"block":"bullet","text":"Evaporation — the sun turns liquid water into vapor","emphasis":"none","indent":0}
   Max 130 chars. indent: 0 = main point, 1 = sub-point.

4. DIAGRAM — you describe the CONTENT only; the app computes every coordinate, size and color.
   Every scene needs at least one (see DIAGRAM FLOOR); draw more whenever a picture teaches faster than a sentence.
   Pick the kind by what the CONTENT is. If two fit, pick the one further down this list:
   | ordered stages of a process (glycolysis, digestion)     | flow     |
   | a repeating loop (water / cardiac / Krebs cycle)        | cycle    |
   | how one quantity changes with another (v-t, decay)      | axes     |
   | contrasting 2-3 things side by side (ionic vs covalent) | compare  |
   | 2-5 concrete THINGS you can picture, as icons (causes,  | picture  |
   |   resources, sectors, tools, the actors in a story)     |          |
   | 2-3 groups of PEOPLE / sides (Democrats vs Republicans, | groups   |
   |   House vs Senate, buyers vs sellers, two armies)       |          |
   | levels stacked on each other (OSI, atmosphere, Maslow)  | stack    |
   | events in time order (history, how a rule changed)      | timeline |
   | a hierarchy that branches (taxonomy, org chart)         | tree     |
   | two independent factors crossed (SWOT, risk 2x2)        | matrix   |
   | what two or three groups share and don't (prokaryotes)  | venn     |
   | numbers you can compare by length (78% nitrogen)        | bars     |
   | a formula whose symbols need naming (F=ma, PV=nRT)      | equation |
   | a PHYSICAL OBJECT you could photograph (heart, circuit) | figure   |
   | a MACHINE or anything that MOVES (pump, pendulum, orbit) | figure, with motion (see MOVING FIGURES) |

   Field signatures (`?` = optional, numbers are max chars). Every "role" is a COLOR ROLE name:
   flow      stages[2-6]{text<=28,note?<=26,role?}; links?[n-1]<=18  (links[i] labels stage i -> i+1, "" = none)
   cycle     nodes[3-6]{text,role?} clockwise, text<=26 chars for 3-4 nodes but <=16 for 5-6 (they share one
             circle, and long names there squeeze out the arrows between them);
             links?[n]<=18 (last closes the loop); title?<=24 (hub)
   axes      x?<=24; y?<=24; curves[1-3]{label?<=20,shape,role?}; marks?[<=2]{x:0-1,label?<=14}
             shape: linear-up|linear-down|flat|exp-up|exp-down|saturating|parabola-up|parabola-down|s-curve|sine|step|peak|u-curve
             or points:[[x,y]...] 2-12 pairs normalized 0-1, y UP (points win over shape)
   compare   columns[2-3]{header,rows,role?}  2 columns: header<=26, AT MOST 4 rows <=40 chars
             3 columns: header<=18, AT MOST 4 rows <=24 chars (three columns split the same width)
             A 5th row is DROPPED by the board, so never write — or narrate — more than 4.
             Every column SAME row count; row i answers the same question in each.
   stack     shape?:layers|pyramid|funnel; layers[2-6]{text<=26,note?<=20,role?}  FIRST entry = TOP
   timeline  events[2-6]{at?<=10,text<=30,role?}  in time order; `at` is the date/marker
   tree      root{text<=22,role?}; branches[1-4]{text<=20,children?[<=3]<=18,role?}
   matrix    x?<=18 (what grows RIGHT); y?<=18 (what grows UP); quadrants[EXACTLY 4]{text<=20,note?<=26,role?} in TL,TR,BL,BR order
   venn      sets[2-3]{text<=18,items?[<=3]<=20,role?}; overlap?[<=3]<=20  (3 sets => <=2 items each)
   bars      shape?:grouped|stacked; unit?<=6; bars[2-6]{text<=18,value:NUMBER,role?}
   equation  expr<=40; terms[<=5]{sym<=6,text<=24,role?}   every `sym` MUST appear verbatim inside `expr`
   groups    groups[2-3]{text<=18,icon?,points?[<=3]<=26,role?}  each group is DRAWN as a crowd of people under a
             speech bubble holding its `icon` (a symbol from ICONS below), name beneath, then its points.
             Pick the icon that IS the group's symbol (donkey = Democrats, elephant = Republicans, gavel = courts),
             and the role that is the group's real colour where it has one (Democrats water/blue, Republicans heat/red).
   picture   tiles[2-5]{text<=22,icon,note?<=24,role?}; linked?:true  each tile is a big ICON in a coloured circle,
             its text beneath. `linked`:true draws arrows tile to tile (a story in pictures: cause -> effect).
             Every icon MOVES on the board like the thing it shows, so pick icons that move meaningfully
             (heart, gear, sun, rocket, fire, plant, virus, car, money, water) and say what the learner sees moving.
             `icon` is ONE plain English noun for the thing to draw (volcano, vaccine, rocket, factory, tiger, oil,
             soldier, castle, farmer, money). Any common noun works; ICONS below are guaranteed. Every tile needs one.
   figure    glyph:<name from STOCK GLYPHS>; labels[<=10]{text<=22,part}   <- ALWAYS use this form when a glyph exists
             width,height; items[shape primitives]; labels[<=10]{text<=22,x,y,side?}   <- only when NO glyph fits

   Worked examples — the rest follow the same shape:
   {"block":"diagram","kind":"flow","placement":"full","caption":"Glycolysis","stages":[{"text":"Glucose","role":"plant"},{"text":"G6P"},{"text":"Pyruvate","role":"energy","note":"net 2 ATP"}],"links":["hexokinase",""]}
   {"block":"diagram","kind":"timeline","caption":"How credit-loss rules changed","events":[{"at":"pre-2008","text":"IAS 39: loss booked once incurred","role":"heat"},{"at":"2008","text":"Financial crisis","role":"highlight"},{"at":"2018","text":"IFRS 9: expected loss","role":"plant"}]}
   {"block":"diagram","kind":"groups","placement":"full","caption":"America's two main parties","groups":[{"text":"Democrats","icon":"donkey","role":"water","points":["Bigger federal role","Left / liberal"]},{"text":"Republicans","icon":"elephant","role":"heat","points":["Smaller government","Right / conservative"]}]}
   {"block":"diagram","kind":"picture","placement":"full","caption":"How a vaccine protects you","linked":true,"tiles":[{"text":"Weakened virus","icon":"virus","role":"heat"},{"text":"Vaccine injected","icon":"vaccine"},{"text":"Antibodies made","icon":"shield","role":"plant"},{"text":"Protected","icon":"heart","role":"water"}]}
   ICONS (for groups and picture): """ + ", ".join(ICON_NAMES) + """

   All kinds: placement "right" (text flows beside — good for a compact axes) | "full" (own full-width band, DEFAULT) | "center". caption optional ≤60 chars, drawn beneath.
   If NO kind fits the content, do NOT invent coordinates — write bullets instead.

STOCK GLYPHS — real pictures the app draws itself, perfectly. You supply ONLY the name and the parts.
Available glyphs, by subject:
""" + GLYPH_CATALOGUE + """
{"block":"diagram","kind":"figure","glyph":"heart","placement":"full","caption":"The human heart","labels":[{"text":"Right atrium","part":"right_atrium"},{"text":"Left ventricle","part":"left_ventricle"},{"text":"Aorta","part":"aorta"},{"text":"Superior vena cava","part":"superior_vena_cava"}]}
Write `part` as the ordinary anatomical/technical name of that piece, lower_snake_case. Name 6-10 real
parts of THAT object — a part the glyph does not have is dropped. Send NO items and NO width/height.
`text` is what gets DRAWN beside the part, so make it the part's NAME and nothing else: "Right atrium",
never "Right atrium — receives deoxygenated blood". Past 22 characters it is cut off mid-phrase with an
ellipsis, and what the part DOES belongs in the narration, which has room for it.
If the object HAS a glyph, using the glyph is mandatory: hand-drawn items can never match it.
If the object is NOT in the list above, still set "glyph" to its plain lower_snake_case name AND
send items+labels as the backup drawing (see MOVING FIGURES). The app draws real moving art from the
name. Never invent a name for an object already listed under another one.

ANIMATED GLYPHS — every stock glyph MOVES on the board by itself, like a working model, so describe the
motion the student is watching ("see the piston drop", "watch the blood flow"). These ones are staged
processes with named stages you can point at:
""" + RIG_CATALOGUE + """
For a staged glyph, draw the figure ONCE, then teach its stages over the following steps of the SAME scene
(narration-only steps, "blocks": [], are ideal). On any step, next to "narration" and "blocks", add
"animate":{"state":"<state>"} and the moving figure slows down and lights up that stage while you
narrate it. Go through the states in cycle order, one per step, and make that step's narration explain
exactly that stage. "animate":{} runs the whole cycle — use it on the step that first draws the figure
and on a recap step. Add "mode":"hold" only to freeze the figure on a stage. Never write "animate" in a
scene without a staged figure.
{"narration":"Now the power stroke: the spark plug fires, the burning gas expands and drives the piston down.","blocks":[],"animate":{"state":"power"}}

FIGURE ITEMS (the ONLY place you may write coordinates — every color value is a ROLE name):
Use `figure` ONLY for a physical object a camera could photograph, drawable with ≤8 shapes.
NEVER for an abstract, financial, legal or process idea — those are compare / timeline / flow / matrix / stack.
Coordinates are LOCAL: 0..width × 0..height, (0,0) top-left. width 120-660, height 100-420 (a diagram block's own items; a separately drawn moving figure uses 220-560 × 180-400).
- {"type":"circle","cx":50,"cy":50,"r":30,"stroke":"energy","fill":"energy","strokeWidth":2}   ("fill":"none" allowed)
- {"type":"ellipse","cx":150,"cy":60,"rx":60,"ry":30,"stroke":"water","fill":"water","strokeWidth":2}
- {"type":"rect","x":10,"y":10,"w":80,"h":40,"stroke":"plant","fill":"plant","strokeWidth":1,"rx":4}
- {"type":"line" | "arrow","x1":0,"y1":0,"x2":100,"y2":100,"stroke":"ink","strokeWidth":2,"dash":false}
- {"type":"path","d":"M... C...","stroke":"heat","fill":"none","strokeWidth":2}   (smooth cubic curves; must stay inside the box)
NO text/annotation/brace items inside a figure — name every part in "labels" instead, where x,y is the
point ON the figure being named; the app places that text outside with a leader line. Show distinctive
features (valves, + and − terminals, rings). Keep 15+ local px between separate shapes.

MOVING FIGURES — when the lesson is about a physical thing or how something WORKS or MOVES (a machine, a
mechanism, an orbit, a projectile, a flow through an organ) and no stock glyph fits, a figure is the BEST
diagram: prefer it over flow, cycle or picture, which only name the steps. Name the object in "glyph"; the
app then redraws it in detail and makes it move by itself, so say what the student will SEE moving. Your
items are only the backup: keep them to 3-6 simple shapes, and give 4-8 labels (text + rough x,y).
To make the backup move too, add "part":"<name>" to each item that moves and "motion" to the figure block:
"motion":{"period":3,"motions":[{"part":"<name>","type":T, ...}]}   T and its fields, one entry per part:
rotate pivot:[x,y] turns:1 | swing pivot:[x,y] amp:25 | slide by:[dx,dy] | travel path:[[x,y],[x,y]] |
link from:<partA> to:<partB> (a rod pinned to two moving parts) | pulse pivot:[x,y] amp:0.08 | flow speed:4
(dashes run along a line or arrow) | flash | fade.   A part must stay inside the box as it moves.

COLOR ROLES (the board is a warm CREAM smart-board — light background, dark ink; the app maps each role to a matched stroke, soft fill and readable label color):
- Name colors by MEANING with these roles ONLY — never hex codes, never white/light colors:
  ink (default outlines/text) | muted (secondary notes) | highlight (THE one key thing — brand orange)
  energy (ATP, sunlight, power) | heat (heat, oxygenated blood, warnings) | water (water, cool, deoxygenated blood)
  plant (plants, positive/correct) | biology (cells, tissue, organs) | process (mechanisms, technology)
  abstract (math, forces, fields) | structure (earth, containers, bones)
- Max 3-4 roles per scene. Same role = same meaning across ALL scenes (arteries always heat, veins always water).

TEACHING STYLE:
- Conversational narration, like a friendly teacher; each step explains ONE idea while its blocks appear.
- Text blocks carry the key facts and numbers from the research; bullets for enumerations; para + "strike" for myths, followed by the correction.
- Narration says MORE than the board shows — the board holds the essence, like real chalkboard notes.
- NARRATE THE DIAGRAM. The board is silent: a diagram teaches nothing the narration does not say.
  A step whose block is a diagram must WALK the picture out loud — flow/cycle: name the stages in
  order and what drives each arrow; axes: say what each axis measures and what the curve DOES;
  figure: say what each labelled part is FOR; groups: name each group, its symbol and what it stands for; timeline/stack/tree/venn/bars/matrix: read the entries
  and say why they sit where they sit.
- A COMPARE table is the strictest case, because a table is a picture of an argument. Say what the
  columns are, then contrast the rows ONE BY ONE in the order they are drawn — row 1 of every column,
  then row 2, and so on — and finish with the ONE difference that matters most.
  "Let's compare these two" is NOT narrating a table: announcing a table and moving on teaches nothing.
- Write compare rows in PARALLEL: row i of every column must answer the SAME question (row 1 = the
  mechanism, row 2 = which things it applies to, ...), and every column must have the SAME number of
  rows. They are drawn side by side on one line, so a row with nothing opposite it reads as a mistake.
- Narration length follows the board, because narration IS the step's screen time — the lesson advances
  when the narration for a step finishes. A text-only step takes 1-2 sentences; a step carrying a
  diagram takes 2-4, or the picture is gone before the learner has finished reading it.
- SPLIT a long walkthrough across steps instead of writing one huge narration. Blocks stay on the board
  for the whole scene, so the step that draws the diagram narrates the first part of it and the NEXT
  steps ("blocks": []) walk the rest while it is still up. Four short steps in front of a table beat one
  minute-long paragraph in front of the same table: the board is frozen either way, but the learner
  gets a place to breathe. A compare table normally wants one step per row.
- End with a summary scene of bullets.

PLAN BEFORE WRITING (mentally, per scene): 1) the 3-5 key ideas as text blocks, 2) whether a diagram helps, which KIND fits the content, and its exact stages/parts/curves from the research, 3) which roles carry meaning, 4) what appears at each step.

FEW-SHOT EXAMPLE (one scene, abbreviated):
{
  "scene_title": "Tokens: The Basics",
  "steps": [
    {
      "narration": "Let's clear up what a token actually is, Ali — it's smaller than you think.",
      "blocks": [
        {"block":"heading","text":"What is a Token?"},
        {"block":"para","text":"Tokens are the LLM's fundamental language unit — not whole words.","emphasis":"underline"}
      ]
    },
    {
      "narration": "A common myth is that one token equals one word. In reality, tokens are often just pieces of words.",
      "blocks": [
        {"block":"para","text":"Myth: one token = one word","color":"heat","emphasis":"strike"},
        {"block":"bullet","text":"Reality: often subwords, characters or punctuation","color":"plant","emphasis":"none","indent":0}
      ]
    },
    {
      "narration": "Watch how a single word breaks apart on its way into the model.",
      "blocks": [
        {"block":"diagram","kind":"flow","placement":"full","caption":"One word, three tokens","stages":[{"text":"unbelievable","role":"ink"},{"text":"un / believ / able","role":"highlight","note":"3 tokens"}],"links":["tokenizer"]}
      ]
    }
  ]
}"""

# ── ADK Agent definitions ──────────────────────────────────────
class _KeyedGemini(Gemini):
    """Gemini model bound to a specific API key, so we can rotate keys on quota errors."""

    api_key: str

    @property
    def api_client(self) -> Client:
        return get_client(self.api_key)


_session_service = InMemorySessionService()


def _build_runners(
    name: str,
    model_name: str,
    instruction: str,
    tools: list | None = None,
    gen_config: "types.GenerateContentConfig | None" = None,
) -> list[Runner]:
    """Build one Runner per configured Gemini key (tried in order). Falls back to the
    env-default key if none are explicitly configured."""
    runners: list[Runner] = []
    keys: list[str | None] = list(GEMINI_API_KEYS) or [None]
    for key in keys:
        model = _KeyedGemini(model=model_name, api_key=key) if key else model_name
        agent = Agent(
            name=name,
            model=model,
            instruction=instruction,
            tools=tools or [],
            generate_content_config=gen_config or types.GenerateContentConfig(safety_settings=SAFETY_SETTINGS),
        )
        runners.append(Runner(app_name="clarimind", agent=agent, session_service=_session_service))
    return runners


def _runners_with_downgrade(
    name: str,
    model_name: str,
    downgrade_model: str,
    instruction: str,
    tools: list | None = None,
    gen_config: "types.GenerateContentConfig | None" = None,
    downgrade_gen_config: "types.GenerateContentConfig | None" = None,
) -> list[Runner]:
    """Primary-model runners (one per key) followed by downgrade-model runners.

    `_drive_gemini` walks this list in order and rotates on any exception, so an
    appended rung gives model fallback for free:
        3.7 key1 → 3.7 key2 → 3.7 key3 → 2.5 key1 → … → Groq → DO.

    A newly-GA model can return 503 "experiencing high demand" for a whole hour,
    and because that is model-wide it fails every key at once. Without this rung
    the request leaves Gemini entirely and lands on the paid backstop.
    """
    runners = _build_runners(name, model_name, instruction, tools, gen_config)
    if downgrade_model and downgrade_model != model_name:
        runners += _build_runners(
            f"{name}_downgrade", downgrade_model, instruction, tools,
            downgrade_gen_config if downgrade_gen_config is not None else gen_config,
        )
    return runners


# The active lesson prompt is selected once at startup (LESSON_DSL_VERSION env,
# default 2). validate_lesson() still dispatches on the payload's actual shape,
# so a model that answers in the other format renders fine either way.
ACTIVE_DSL_PROMPT = DSL_SYSTEM_PROMPT_V2 if LESSON_DSL_VERSION >= 2 else DSL_SYSTEM_PROMPT

# Stand-in for the research step when web grounding is unavailable — either
# deliberately (length=micro) or because every provider is down. The lesson
# agent teaches from its own knowledge; the board looks the same, the facts are
# just not freshly grounded.
UNGROUNDED_RESEARCH_STUB = (
    "Concise lesson on '{topic}'. Use core, widely-taught facts about the topic; "
    "no exhaustive research or diagram checklist is needed. Keep it short and COMPLETE."
)

_research_runners = _runners_with_downgrade(
    "topic_researcher", GEMINI_RESEARCH_MODEL, GEMINI_RESEARCH_MODEL_DOWNGRADE,
    RESEARCH_PROMPT, [google_search],
)
# Lesson JSON benefits from a mid temperature (stable structure, lively prose)
# and an explicit JSON mime so Gemini never wraps the payload in markdown. The
# research runner keeps defaults: it uses the google_search tool, which is
# incompatible with a JSON response mime.
_THINKING_LEVELS = {
    "minimal": types.ThinkingLevel.MINIMAL,
    "low": types.ThinkingLevel.LOW,
    "medium": types.ThinkingLevel.MEDIUM,
    "high": types.ThinkingLevel.HIGH,
}


def _thinking_config() -> "types.ThinkingConfig | None":
    """Thinking level for lesson generation, or None on a model that predates it.
    An unknown level in .env is a typo, not a reason to crash the server."""
    level = _THINKING_LEVELS.get(GEMINI_LESSON_THINKING.strip().lower())
    if level is None:
        logger.warning(
            "[CONFIG] GEMINI_LESSON_THINKING=%r is not one of %s — using LOW",
            GEMINI_LESSON_THINKING, sorted(_THINKING_LEVELS),
        )
        level = types.ThinkingLevel.LOW
    return types.ThinkingConfig(thinking_level=level)


_LESSON_GEN_CONFIG = types.GenerateContentConfig(
    safety_settings=SAFETY_SETTINGS,
    temperature=0.55,
    # Every model in the chain (3.5-flash, 3.5-flash-lite, 2.5-flash, 2.5-flash-lite)
    # allows 65536 out, so this is safe on the downgrade rungs too. The per-scene block
    # budgets cap real content well below it; the headroom just stops a long lesson
    # truncating mid-JSON.
    max_output_tokens=32768,
    response_mime_type="application/json",
    thinking_config=_thinking_config(),
)

_lesson_runners = _runners_with_downgrade(
    "lesson_generator", GEMINI_LESSON_MODEL, GEMINI_LESSON_MODEL_DOWNGRADE,
    ACTIVE_DSL_PROMPT, gen_config=_LESSON_GEN_CONFIG,
    # `thinking_level` is a Gemini 3.x parameter; a 2.5 model rejects it with a 400,
    # which would break the very rung being added as a safety net.
    downgrade_gen_config=_LESSON_GEN_CONFIG.model_copy(update={"thinking_config": None}),
)
_quiz_runners = _runners_with_downgrade(
    "quiz_generator", GEMINI_QUIZ_MODEL, GEMINI_QUIZ_MODEL_DOWNGRADE, QUIZ_GENERATION_PROMPT
)


# Failures that depend on the MODEL, not on which API key asked. Retrying these
# across sibling keys always fails the same way, so the chain jumps straight to
# the downgrade model instead. 429 (quota) and 401/403 (auth) are deliberately
# absent — those ARE per-key and must keep rotating.
_MODEL_WIDE_ERROR_MARKERS = ("503", "UNAVAILABLE", "overloaded", "high demand", "404", "NOT_FOUND")


class GeminiStalled(TimeoutError):
    """A Gemini call went silent for longer than GEMINI_STALL_SECONDS."""


async def _until_stalled(events, seconds: float):
    """Yield from an async iterator, raising GeminiStalled after `seconds` of silence."""
    iterator = events.__aiter__()
    try:
        while True:
            try:
                event = await asyncio.wait_for(iterator.__anext__(), timeout=seconds)
            except StopAsyncIteration:
                return
            except TimeoutError as e:
                raise GeminiStalled(f"no answer for {seconds:g}s (stalled stream)") from e
            yield event
    finally:
        closer = getattr(iterator, "aclose", None)
        if closer is not None:
            with contextlib.suppress(Exception):
                await closer()


def _is_model_wide_error(err: Exception) -> bool:
    if isinstance(err, GeminiStalled):
        return True
    text = f"{type(err).__name__}: {err}"
    return any(marker in text for marker in _MODEL_WIDE_ERROR_MARKERS)


# Failures that belong to ONE key: it is out of quota, or it is not a valid key.
# The next request should start somewhere else rather than rediscovering this.
# Transient network errors are deliberately absent — they say nothing about the key.
_KEY_EXHAUSTED_MARKERS = (
    "429", "RESOURCE_EXHAUSTED", "quota", "Quota",
    "401", "UNAUTHENTICATED", "403", "PERMISSION_DENIED", "API key not valid",
)


def _one_line(err: Exception, limit: int = 300) -> str:
    """Collapse an exception to a single greppable line.

    The ADK's 429 arrives with a blank first line and its detail on the ones
    after, so the multi-line default renders as "failed: " with nothing on it
    and the real reason lands on unattributed lines further down the log.
    """
    text = " ".join(f"{err}".split()) or type(err).__name__
    return text if len(text) <= limit else text[: limit - 1] + "…"


def _is_key_exhausted_error(err: Exception) -> bool:
    text = f"{type(err).__name__}: {err}"
    return any(marker in text for marker in _KEY_EXHAUSTED_MARKERS)


# Public aliases. The voice WebSocket (backend/main.py) has to tell a quota death
# apart from a provider blip so it can say which one happened, and it must reach
# the same verdict as the lesson pipeline does. One marker set, not two that drift.
is_model_wide_error = _is_model_wide_error
is_key_exhausted_error = _is_key_exhausted_error


# ── Key rotation ──────────────────────────────────────────────────
# Without this, `runners` is walked from index 0 every time: key 1 serves every
# request, keys 2-3 only ever run after key 1 has already failed. Free-tier quota
# is per key, so that is one key's worth of capacity with two idle spares — and
# after key 1 exhausts, every later request burns a guaranteed-failed call on it
# first. Rotation makes the three keys share load; cooldowns stop a known-dead key
# from being probed on every request.

_key_cursor = itertools.count()

# (model, api_key) -> unix time when the key may be tried at full priority again.
# Keyed on the PAIR because quota is per key AND per model: key 1 being out on
# 3.5-flash says nothing about key 1 on the 2.5-flash downgrade rung.
_key_cooldowns: dict[tuple[str, str], float] = {}


def _runner_identity(runner: Runner) -> tuple[str, str]:
    """(model, api_key) for a runner. Empty api_key = the ambient env-default key."""
    model = runner.agent.model
    return (
        str(getattr(model, "model", model)),
        str(getattr(model, "api_key", "") or ""),
    )


def _cooling(identity: tuple[str, str], now: float) -> bool:
    until = _key_cooldowns.get(identity)
    if until is None:
        return False
    if until <= now:
        del _key_cooldowns[identity]
        return False
    return True


def _note_key_exhausted(identity: tuple[str, str], now: float) -> None:
    if GEMINI_KEY_COOLDOWN_SECONDS > 0:
        _key_cooldowns[identity] = now + GEMINI_KEY_COOLDOWN_SECONDS


def _note_key_ok(identity: tuple[str, str]) -> None:
    """A success proves the key is live — drop any stale cooldown on it."""
    _key_cooldowns.pop(identity, None)


def _key_label(api_key: str) -> str:
    """Stable name for a key. NOT its position in the try-order — with rotation on,
    those differ every request, and a log that renumbered the keys per request would
    make "which key is out of quota?" unanswerable. Never logs the key itself."""
    if not api_key:
        return "env-default"
    try:
        return f"key{GEMINI_API_KEYS.index(api_key) + 1}"
    except ValueError:
        return "key?"


def _ordered_runners(runners: list[Runner], now: float) -> list[Runner]:
    """Try-order for one request: models in their original order, keys rotated.

    Rotation happens WITHIN each model group, never across the flat list. Rotating
    the flat list would reorder the models too, so a request could reach the 2.5
    downgrade rung while 3.5 keys were still untried — which defeats the point of
    having a primary model at all. Grouping also keeps each model's runners
    contiguous, which `_drive_gemini`'s model-wide skip relies on.

    Within a group, keys on cooldown sink to the back rather than being dropped:
    a probably-exhausted key is still a better bet than leaving Gemini entirely.
    """
    groups: dict[str, list[Runner]] = {}
    for runner in runners:
        groups.setdefault(_runner_identity(runner)[0], []).append(runner)

    offset = next(_key_cursor) if GEMINI_KEY_ROTATION else 0
    ordered: list[Runner] = []
    for group in groups.values():
        start = offset % len(group)
        rotated = group[start:] + group[:start]
        ready = [r for r in rotated if not _cooling(_runner_identity(r), now)]
        cooling = [r for r in rotated if _cooling(_runner_identity(r), now)]
        ordered.extend(ready + cooling)
    return ordered


async def _drive_gemini(
    runners: list[Runner],
    *,
    user_id: str,
    content: "types.Content",
    progress_label: str | None = None,
    t0: float | None = None,
    on_text: "Callable[[str | None], None] | None" = None,
) -> tuple[str, object | None, int]:
    """Try each keyed Gemini runner in order. Returns (text, usage_metadata, event_count)
    from the first runner that completes without raising. Raises the last exception if
    every runner fails (so the caller can fall back to Groq).

    The list is primary-model runners (one per API key) followed by downgrade-model
    runners — see `_runners_with_downgrade`. `_ordered_runners` then rotates the keys
    within each model group, so consecutive requests do not all start on key 1.

    A MODEL-WIDE failure short-circuits the remaining keys for that model: retrying a
    503 "high demand" or a 404 on two more keys cannot succeed and just adds ~8s
    before the downgrade rung gets its turn. Key-specific failures (429 quota, 401
    auth) still rotate keys — that is the whole point of having several — and also
    put that key on cooldown so the next request skips it.

    With `on_text`, the runner streams (SSE): each partial chunk goes to `on_text`
    as it arrives, and None first on every attempt, since a new key starts the
    answer over. Only the final, aggregated event counts toward the returned text —
    in SSE mode it repeats everything the partials already carried."""
    from backend import config as _config

    last_err: Exception | None = None
    skip_model: str | None = None
    now = time.time()
    attempts = _ordered_runners(runners, now)
    for idx, runner in enumerate(attempts):
        identity = _runner_identity(runner)
        model, api_key = identity
        if skip_model is not None and model == skip_model:
            continue
        skip_model = None
        session_id = str(uuid.uuid4())
        await _session_service.create_session(
            app_name="clarimind", user_id=user_id, session_id=session_id
        )
        text = ""
        event_count = 0
        usage = None
        stream_kwargs = {}
        if on_text is not None:
            on_text(None)
            stream_kwargs["run_config"] = RunConfig(streaming_mode=StreamingMode.SSE)
        try:
            async for event in _until_stalled(runner.run_async(
                user_id=user_id, session_id=session_id, new_message=content,
                **stream_kwargs,
            ), _config.GEMINI_STALL_SECONDS):
                event_count += 1
                partial = on_text is not None and bool(getattr(event, "partial", False))
                if event.content and event.content.parts:
                    for part in event.content.parts:
                        if part.text and not getattr(part, "thought", False):
                            if partial:
                                on_text(part.text)
                            else:
                                text += part.text
                if getattr(event, "usage_metadata", None):
                    usage = event.usage_metadata
                if progress_label and t0 is not None and event_count % 5 == 0:
                    logger.info(
                        "[%s] ... %d events received so far (%.1fs)",
                        progress_label, event_count, time.time() - t0,
                    )
            _note_key_ok(identity)
            # Which key actually served. Without this, rotation and cooldowns are
            # invisible until something breaks — only failures were ever logged.
            logger.info("[GEMINI] %s served by %s", model, _key_label(api_key))
            return text, usage, event_count
        except Exception as e:
            last_err = e
            model_wide = _is_model_wide_error(e)
            if model_wide:
                skip_model = model
            elif _is_key_exhausted_error(e):
                # This key, not this model. Remember it so the next request starts
                # elsewhere instead of rediscovering the same dead key.
                _note_key_exhausted(identity, time.time())
            more = idx + 1 < len(attempts)
            logger.warning(
                "[GEMINI] %s %s (attempt %d/%d) failed: %s%s",
                model, _key_label(api_key), idx + 1, len(attempts), _one_line(e),
                " — model-wide, skipping its remaining keys" if model_wide and more
                else " — trying next key" if more
                else " — nothing left to try",
            )
    raise last_err  # type: ignore[misc]


# Cap on the research text handed to the lesson agent. Research output is
# otherwise unbounded, and a scene holds at most 9 text blocks and 2 diagrams —
# facts past this point cannot reach the board and only buy input tokens and
# decode latency.
MAX_RESEARCH_CHARS = 6000


def _trim_research(text: str, limit: int = MAX_RESEARCH_CHARS) -> str:
    """Cap research length while keeping both ends.

    RESEARCH_PROMPT asks for three parts in order: factual research, then the
    DIAGRAM PLAN, then the SCENE BREAKDOWN. The last two are what the board is
    actually built from, so truncating the head — the obvious implementation —
    would throw away precisely the part that matters most and quietly degrade
    every diagram. Keep the opening facts and the closing plan, and drop from the
    middle, where the prose repeats itself most.
    """
    if len(text) <= limit:
        return text
    marker = "\n\n[... middle of research trimmed for length ...]\n\n"
    budget = limit - len(marker)
    head_len = int(budget * 0.55)
    tail_len = budget - head_len
    head = text[:head_len].rsplit("\n", 1)[0] or text[:head_len]
    tail = text[-tail_len:].split("\n", 1)[-1] or text[-tail_len:]
    return f"{head}{marker}{tail}"


def _summarize_usage(usage, fallback_usage: dict | None) -> tuple[dict | None, str | None, str]:
    """Normalize one agent's token usage into (usage_dict, model, log_suffix).

    `usage` is a Gemini usage_metadata object (or None); `fallback_usage` is the
    dict an OpenAI-compatible fallback provider returned. `usage_dict` is None
    only when neither path reported usage, and holds token counts ONLY — Langfuse
    types its usage payload as numbers, so the provider name comes back alongside
    rather than mixed in. `model` is None unless a fallback provider answered, in
    which case the run must not be priced at the Gemini rate.

    The cached count is logged even when zero, on purpose: implicit prompt caching
    is meant to discount the repeated ~2.3k-token system prompt by 90%, and a
    persistent `cached=0` is the only visible sign that it stopped working.
    """
    d = usage_from_metadata(usage)
    if d:
        return d, None, (
            f" | tokens in={d['input']} out={d['output']} "
            f"total={d['total']} cached={d['cached']}"
        )
    if fallback_usage:
        d = {
            "input": int(fallback_usage.get("input", 0)),
            "output": int(fallback_usage.get("output", 0)),
            "total": int(fallback_usage.get("total", 0)),
            "cached": int(fallback_usage.get("cached", 0)),
        }
        return d, fallback_usage.get("model"), (
            f" | tokens in={d['input']} out={d['output']} "
            f"total={d['total']} (fallback)"
        )
    return None, None, ""


_GROQ_FIRST = LLM_PRIMARY == "groq"

# In groq-first mode Gemini is the backup, and it answers a lesson in ~4s. When
# Groq's per-minute token window says "try again in 20s" (two topics back to
# back), waiting is slower than handing the call to Gemini, so only short waits
# are honoured.
_GROQ_MAX_RATE_WAIT = 6.0


def _is_json_object(text: str) -> bool:
    """True when `text` (fences allowed) parses as a JSON object."""
    try:
        return isinstance(json.loads(strip_fences(text)), dict)
    except (ValueError, TypeError):
        return False


def _lesson_problem(text: str, include_quiz: bool, length: str) -> str | None:
    """Why `text` would fail the parse/validate step below, or None if it passes.

    Run on the Groq rung's answer so a structurally broken lesson (valid JSON,
    wrong shape — e.g. a step that is a string) goes to Gemini instead of
    surfacing as a 422 after a provider already answered.
    """
    try:
        data = json.loads(strip_fences(text))
        if not isinstance(data, dict):
            return "not a JSON object"
        validate_lesson(
            data,
            text_budget=SCENE_MAX_TEXT_BLOCKS if include_quiz else SCENE_MAX_TEXT_BLOCKS_TEACH_ONLY,
            diagram_budget=SCENE_MAX_DIAGRAMS_FIDELITY if length == "max" else SCENE_MAX_DIAGRAMS,
        )
    except Exception as e:  # noqa: BLE001 - any failure means "do not use this answer"
        return str(e)[:200] or type(e).__name__
    return None


def strip_fences(text: str) -> str:
    """Remove markdown code fences and any trailing text outside the JSON object."""
    text = text.strip()
    text = re.sub(r"^```(?:json)?\s*\n?", "", text)
    text = re.sub(r"\n?```\s*$", "", text)
    text = text.strip()
    # Extract the outermost JSON object — agent may append commentary after the JSON
    start = text.find("{")
    if start == -1:
        return text
    depth = 0
    in_string = False
    escape = False
    for i in range(start, len(text)):
        c = text[i]
        if escape:
            escape = False
            continue
        if c == "\\":
            escape = True
            continue
        if c == '"' and not escape:
            in_string = not in_string
            continue
        if in_string:
            continue
        if c == "{":
            depth += 1
        elif c == "}":
            depth -= 1
            if depth == 0:
                return text[start:i + 1]
    return text


# ── Geometry sanitation (v1 absolute-coordinate lessons) ──────────
# The LLM emits absolute pixel coordinates and routinely violates the prompt's
# soft layout rules. These repairs enforce the invariants the renderer can't:
# everything inside the safe area, no fake bullet dots on top of sentences,
# no underlines through glyphs, no text lines stacked on each other.

_SAFE_X0, _SAFE_X1 = 60.0, 720.0
_SAFE_Y0, _SAFE_Y1 = 80.0, 620.0
# Average Caveat glyph width as a fraction of fontSize — same factor the
# frontend annotation renderer uses to size its background box.
_CHAR_W = 0.45
_MAX_TEXT_WIDTH = 600.0


def _text_font_size(draw: dict) -> float:
    default = 18.0 if draw.get("type") == "annotation" else 20.0
    return max(_num(draw.get("fontSize"), default), 10.0)


def _text_bbox(draw: dict) -> tuple[float, float, float, float]:
    """Estimated (x0, y0, x1, y1) box of a center-anchored text/annotation draw."""
    fs = _text_font_size(draw)
    width = len(str(draw.get("content") or "")) * fs * _CHAR_W
    x = _num(draw.get("x"), 390.0)
    y = _num(draw.get("y"), 100.0)
    if draw.get("type") == "annotation":
        # Annotation renders a padded box centered on (x, y).
        bw, bh = width + 16.0, fs + 16.0
        return (x - bw / 2, y - bh / 2, x + bw / 2, y + bh / 2)
    # Plain text: y is the baseline.
    return (x - width / 2, y - fs * 0.75, x + width / 2, y + fs * 0.25)


def _boxes_overlap(a: tuple, b: tuple) -> bool:
    return a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3]


def _sanitize_text(draw: dict) -> None:
    fs = _text_font_size(draw)
    content = str(draw.get("content") or "")
    width = len(content) * fs * _CHAR_W
    if content and width > _MAX_TEXT_WIDTH:
        # Too wide for the board — shrink to fit rather than let it clip.
        fs = max(16.0, _MAX_TEXT_WIDTH / (len(content) * _CHAR_W))
        draw["fontSize"] = round(fs, 1)
        width = len(content) * fs * _CHAR_W
    half = width / 2
    draw["x"] = _clampf(draw.get("x"), _SAFE_X0 + half, _SAFE_X1 - half, 390.0)
    draw["y"] = _clampf(draw.get("y"), _SAFE_Y0, _SAFE_Y1, 100.0)


def _sanitize_shape(draw: dict) -> None:
    kind = draw.get("type")
    if kind == "circle":
        r = _clampf(draw.get("r"), 2.0, (_SAFE_Y1 - _SAFE_Y0) / 2, 12.0)
        draw["r"] = r
        draw["cx"] = _clampf(draw.get("cx"), _SAFE_X0 + r, _SAFE_X1 - r, 390.0)
        draw["cy"] = _clampf(draw.get("cy"), _SAFE_Y0 + r, _SAFE_Y1 - r, 350.0)
    elif kind == "ellipse":
        rx = _clampf(draw.get("rx"), 3.0, (_SAFE_X1 - _SAFE_X0) / 2, 40.0)
        ry = _clampf(draw.get("ry"), 3.0, (_SAFE_Y1 - _SAFE_Y0) / 2, 20.0)
        draw["rx"], draw["ry"] = rx, ry
        draw["cx"] = _clampf(draw.get("cx"), _SAFE_X0 + rx, _SAFE_X1 - rx, 390.0)
        draw["cy"] = _clampf(draw.get("cy"), _SAFE_Y0 + ry, _SAFE_Y1 - ry, 350.0)
    elif kind == "rect":
        w = _clampf(draw.get("w"), 4.0, _SAFE_X1 - _SAFE_X0, 100.0)
        h = _clampf(draw.get("h"), 4.0, _SAFE_Y1 - _SAFE_Y0, 50.0)
        draw["w"], draw["h"] = w, h
        draw["x"] = _clampf(draw.get("x"), _SAFE_X0, _SAFE_X1 - w, _SAFE_X0)
        draw["y"] = _clampf(draw.get("y"), _SAFE_Y0, _SAFE_Y1 - h, _SAFE_Y0)
    elif kind in ("line", "arrow"):
        draw["x1"] = _clampf(draw.get("x1"), _SAFE_X0, _SAFE_X1, _SAFE_X0)
        draw["x2"] = _clampf(draw.get("x2"), _SAFE_X0, _SAFE_X1, _SAFE_X1)
        draw["y1"] = _clampf(draw.get("y1"), _SAFE_Y0, _SAFE_Y1, _SAFE_Y0)
        draw["y2"] = _clampf(draw.get("y2"), _SAFE_Y0, _SAFE_Y1, _SAFE_Y0)
    elif kind == "brace":
        height = _clampf(draw.get("height"), 20.0, _SAFE_Y1 - _SAFE_Y0, 100.0)
        draw["height"] = height
        draw["x"] = _clampf(draw.get("x"), _SAFE_X0, _SAFE_X1, 390.0)
        draw["y"] = _clampf(draw.get("y"), _SAFE_Y0, _SAFE_Y1 - height, _SAFE_Y0)
    # path: coordinates live inside the d string — left as-is.


def sanitize_geometry(steps: list[dict]) -> None:
    """Repair LLM geometry in place, per scene. The board accumulates draws
    within a scene, so cross-step collisions are real visual collisions."""
    scenes: dict[int, list[dict]] = {}
    for step in steps:
        scenes.setdefault(step.get("scene", 0), []).extend(
            d for d in step.get("draws", []) if isinstance(d, dict)
        )

    for draws in scenes.values():
        texts: list[dict] = []
        for draw in draws:
            if draw.get("type") in ("text", "annotation"):
                _sanitize_text(draw)
                texts.append(draw)
            else:
                _sanitize_shape(draw)

        # Un-stack overlapping text (greedy, in draw order).
        placed: list[tuple[float, float, float, float]] = []
        for draw in texts:
            box = _text_bbox(draw)
            for _ in range(4):
                moved = False
                for prev in placed:
                    if _boxes_overlap(box, prev):
                        new_y = min(prev[3] + _text_font_size(draw) * 0.75 + 8.0, _SAFE_Y1)
                        if new_y > _num(draw.get("y"), 0.0):
                            draw["y"] = new_y
                            box = _text_bbox(draw)
                            moved = True
                if not moved:
                    break
            placed.append(box)

        boxes = [_text_bbox(d) for d in texts]

        # Fake bullet dots: a small filled circle sitting on a sentence gets
        # moved just before the line's left edge, like a real bullet.
        for draw in draws:
            if draw.get("type") != "circle":
                continue
            fill = draw.get("fill")
            if not fill or fill == "none" or _num(draw.get("r"), 0.0) > 16.0:
                continue
            cx, cy = _num(draw.get("cx")), _num(draw.get("cy"))
            for box in boxes:
                if box[0] <= cx <= box[2] and box[1] <= cy <= box[3]:
                    draw["cx"] = max(_SAFE_X0 + 4.0, box[0] - 14.0)
                    draw["cy"] = (box[1] + box[3]) / 2
                    draw["r"] = 4.0
                    break

        # Near-horizontal lines crossing a sentence become clean underlines.
        for draw in draws:
            if draw.get("type") not in ("line", "arrow"):
                continue
            y1, y2 = _num(draw.get("y1")), _num(draw.get("y2"))
            if abs(y2 - y1) > 4.0:
                continue
            x_lo, x_hi = sorted((_num(draw.get("x1")), _num(draw.get("x2"))))
            for box in boxes:
                overlaps_x = x_lo < box[2] and box[0] < x_hi
                crosses_y = box[1] <= (y1 + y2) / 2 <= box[3]
                if overlaps_x and crosses_y:
                    draw["y1"] = draw["y2"] = min(box[3] + 6.0, _SAFE_Y1)
                    draw["x1"], draw["x2"] = box[0], box[2]
                    break


def validate_and_flatten(data: dict) -> dict:
    """Validate lesson JSON and flatten scenes into steps with scene metadata.

    Input format (from Gemini):
    {
        "title": "...",
        "scenes": [
            { "scene_title": "...", "steps": [...] }
        ]
    }

    Output format (for frontend):
    {
        "title": "...",
        "scene_count": N,
        "steps": [
            { "narration": "...", "draws": [...], "scene": 0, "scene_title": "..." }
        ]
    }
    """
    if not isinstance(data, dict):
        raise ValueError("Lesson must be a JSON object")
    if not isinstance(data.get("title"), str) or not data["title"]:
        raise ValueError("Lesson must have a non-empty 'title' string")

    scenes = data.get("scenes")

    # Support both scene-based and flat format
    if isinstance(scenes, list) and len(scenes) > 0:
        flat_steps = []
        for si, scene in enumerate(scenes):
            if not isinstance(scene, dict):
                raise ValueError(f"Scene {si} must be an object")
            scene_title = scene.get("scene_title", f"Scene {si + 1}")
            scene_steps = scene.get("steps")
            if not isinstance(scene_steps, list) or len(scene_steps) == 0:
                raise ValueError(f"Scene {si} must have a non-empty 'steps' array")
            for sj, step in enumerate(scene_steps):
                if not isinstance(step, dict):
                    raise ValueError(f"Scene {si}, step {sj} must be an object")
                if not isinstance(step.get("narration"), str) or not step["narration"].strip():
                    step["narration"] = f"Let's continue with {scene_title}."
                    logger.warning("Scene %d, step %d missing narration — using fallback", si, sj)
                if not isinstance(step.get("draws"), list):
                    raise ValueError(f"Scene {si}, step {sj} must have a 'draws' array")
                for dj, draw in enumerate(step["draws"]):
                    if not isinstance(draw, dict):
                        raise ValueError(f"Scene {si}, step {sj}, draw {dj} must be an object")
                    draw_type = draw.get("type")
                    if draw_type not in VALID_DRAW_TYPES:
                        raise ValueError(
                            f"Scene {si}, step {sj}, draw {dj} has invalid type '{draw_type}'. "
                            f"Must be one of: {', '.join(sorted(VALID_DRAW_TYPES))}"
                        )
                    # Clamp font sizes to minimums
                    if draw_type == "text" and draw.get("fontSize", 20) < 20:
                        draw["fontSize"] = 20
                    if draw_type == "annotation" and draw.get("fontSize", 18) < 18:
                        draw["fontSize"] = 18
                flat_steps.append({
                    "narration": step["narration"],
                    "draws": step["draws"],
                    "scene": si,
                    "scene_title": scene_title,
                })

        sanitize_geometry(flat_steps)
        return {
            "title": data["title"],
            "scene_count": len(scenes),
            "steps": flat_steps,
            "dsl_version": 1,
        }

    # Fallback: flat steps format (legacy)
    steps = data.get("steps")
    if not isinstance(steps, list) or len(steps) == 0:
        raise ValueError("Lesson must have 'scenes' array or 'steps' array")

    for i, step in enumerate(steps):
        if not isinstance(step, dict):
            raise ValueError(f"Step {i} must be an object")
        if not isinstance(step.get("narration"), str) or not step["narration"].strip():
            step["narration"] = "Let's continue."
            logger.warning("Step %d missing narration — using fallback", i)
        if not isinstance(step.get("draws"), list):
            raise ValueError(f"Step {i} must have a 'draws' array")
        for j, draw in enumerate(step["draws"]):
            if not isinstance(draw, dict):
                raise ValueError(f"Step {i}, draw {j} must be an object")
            draw_type = draw.get("type")
            if draw_type not in VALID_DRAW_TYPES:
                raise ValueError(
                    f"Step {i}, draw {j} has invalid type '{draw_type}'. "
                    f"Must be one of: {', '.join(sorted(VALID_DRAW_TYPES))}"
                )
        step["scene"] = 0
        step["scene_title"] = data["title"]

    sanitize_geometry(steps)
    return {
        "title": data["title"],
        "scene_count": 1,
        "steps": steps,
        "dsl_version": 1,
    }


# ── Diagram floor ──────────────────────────────────────────────────
# Every scene (slide) must show at least one picture. The prompt asks for it,
# but models still ship text-only scenes on abstract topics (government,
# history, law), so the validator backfills one from the scene's own content.
# Order of preference: a stock glyph named in the scene's title/heading, then a
# key-term map built from the scene's bullets, then the lesson roadmap.

# Glyph names that are also everyday words in non-science topics ("spring
# elections", "a wave of protests"). Never matched from free text.
_AMBIGUOUS_GLYPH_WORDS = frozenset({"spring", "wave", "seed", "lens", "magnet", "cube", "cone", "lever"})
# Lead-term separators inside a bullet: "Congress — makes the laws".
_TERM_SPLIT = re.compile(r"\s+[—–-]\s+|:\s+|\s+\(|;\s+|,\s+")
_TREE_BRANCH_CHARS = 20
_TREE_ROOT_CHARS = 22


def _scene_glyph(texts: list[str]) -> str | None:
    """A stock glyph whose name appears in the scene's title or heading."""
    for text in texts:
        words = re.findall(r"[a-z]+", text.lower())
        # Longest n-gram first: "water cycle" must beat "water".
        for n in (3, 2, 1):
            for i in range(len(words) - n + 1):
                candidate = "_".join(words[i:i + n])
                if n == 1 and candidate in _AMBIGUOUS_GLYPH_WORDS:
                    continue
                if candidate in GLYPH_NAMES:
                    return candidate
                if candidate.endswith("s") and candidate[:-1] in GLYPH_NAMES:
                    return candidate[:-1]
    return None


_QUESTION_LEAD = re.compile(r"^(how|what|why|when|where|who)\s+((the|a|an|do|does|did|is|are|was|were)\s+)?", re.I)


def _fit_words(text: str, limit: int) -> str:
    """Whole words up to `limit` chars, no ellipsis; "Legislative Branch Details"
    at 20 is "Legislative Branch", which reads as a label, not a cut-off."""
    text = " ".join(text.split())
    if len(text) <= limit:
        return text
    out = ""
    for word in text.split(" "):
        nxt = f"{out} {word}" if out else word
        if len(nxt) > limit:
            break
        out = nxt
    return out.rstrip(" -–—,:;&") or text[:limit]


def _lead_term(text: str) -> str | None:
    """The short term a bullet is about, or None if it has no clean one."""
    head = _TERM_SPLIT.split(text.strip(), maxsplit=1)[0].strip(" .")
    if not head or len(head) > _TREE_BRANCH_CHARS:
        return None
    return head


_NUMBERED = re.compile(r"^\W*(?:step|stage|phase|part|day|round|week)\s*(\d{1,2})\s*[—–\-:.)]+\s*(.+)$", re.I)


def _numbered_stages(steps: list[dict]) -> list[str]:
    """The names of a procedure the scene walks through ("Step 1 – Diagnose:
    ...", "Step 2 – Prototype: ..."), in order, or [] when it has none.

    A worked example told in numbered steps is a flow whether or not the model
    drew one. Drawn as a flow, the board lights each stage as the teacher
    reaches it (frontend board/rigs/walk.ts matches the stage's name in the
    narration), which a roadmap of the lesson never could."""
    named: dict[int, str] = {}
    titled: set[int] = set()            # stages named by a heading of their own
    for s in steps:
        heads = [b.get("text", "") for b in s["blocks"] if b.get("block") == "heading"]
        texts = heads + [b.get("text", "") for b in s["blocks"] if b.get("block") in ("bullet", "para")]
        texts.append(str(s.get("narration") or ""))
        for n, text in enumerate(texts):
            m = _NUMBERED.match(str(text).strip())
            if not m or int(m.group(1)) in named:
                continue
            term = _lead_term(m.group(2))
            if term and term.lower() not in (t.lower() for t in named.values()):
                named[int(m.group(1))] = term
                if n < len(heads):
                    titled.add(int(m.group(1)))
    # Three numbered lines are a procedure. Two are one only when the lesson
    # gave each its own heading ("Step 1: Isolate x", "Step 2: Divide"): a
    # heading is a stage's title, a passing "step 1" in a sentence is not.
    if len(named) >= 3 or (len(named) == 2 and titled == set(named)):
        return [named[k] for k in sorted(named)][:6]
    return _ordinal_stages(steps)


_ORDINAL = re.compile(r"^\W*(?:first(?:ly)?|second(?:ly)?|third(?:ly)?|next|then|after that|finally|lastly|last)\b[,:]?\s+"
                      r"(?:we\s+|you\s+|let'?s\s+|just\s+)?(.+)$", re.I)
_STAGE_CHARS = 26


def _ordinal_stages(steps: list[dict]) -> list[str]:
    """The same for a procedure told in words: "First, square the speed: ...",
    "Next, multiply by the mass: ...", "Finally, apply the half". Each line's
    opening clause is the stage's name."""
    stages: list[str] = []
    for s in steps:
        texts = [b.get("text", "") for b in s["blocks"] if b.get("block") in ("bullet", "para")]
        texts.append(str(s.get("narration") or ""))
        for text in texts:
            m = _ORDINAL.match(str(text).strip())
            if not m:
                continue
            clause = re.split(r"[:.;!?(]|\s[—–-]\s|,\s", m.group(1), maxsplit=1)[0].strip()
            name = _fit_words(clause, _STAGE_CHARS)
            if len(name) < 4 or name.lower() in (st.lower() for st in stages):
                continue
            stages.append(name[:1].upper() + name[1:])
            break                      # one stage a step
    return stages[:6] if len(stages) >= 3 else []


def _backfill_diagram(
    steps: list[dict], *, scene_title: str, lesson_title: str, scene_titles: list[str],
) -> dict | None:
    headings = [b["text"] for s in steps for b in s["blocks"] if b.get("block") == "heading"]
    glyph = _scene_glyph([scene_title, *headings])
    if glyph:
        return {"block": "diagram", "kind": "figure", "glyph": glyph, "placement": "full",
                "caption": scene_title[:70], "labels": []}

    numbered = _numbered_stages(steps)
    if numbered:
        return {"block": "diagram", "kind": "flow", "placement": "full",
                "caption": scene_title[:70], "stages": [{"text": st} for st in numbered]}

    root = (headings[0] if headings else scene_title) or lesson_title
    root = " ".join(root.split())
    terms: list[str] = []
    for s in steps:
        for b in s["blocks"]:
            if b.get("block") == "bullet" and not b.get("indent"):
                term = _lead_term(b.get("text", ""))
                if term and term.lower() not in (t.lower() for t in terms):
                    terms.append(term)
    if len(terms) < 2:
        # No bullets to name: paragraphs that open with their own label
        # ("Action: raise the rate", "Result: demand drops") name themselves.
        for s in steps:
            for b in s["blocks"]:
                text = str(b.get("text", "")).strip() if b.get("block") == "para" else ""
                head = _lead_term(text)
                if head and len(head) < len(text.strip(" .")) and len(head.split()) <= 3                         and head.lower() not in (t.lower() for t in terms):
                    terms.append(head)
    if len(terms) < 2 and len(headings) >= 3:
        # A scene taught under several headings ("First tool: the policy rate",
        # "Second tool: open market operations") is mapped by those headings.
        root = scene_title or lesson_title
        for h in headings:
            name = _fit_words(_TERM_SPLIT.split(h.strip(), maxsplit=1)[-1].strip(" .") or h, _TREE_BRANCH_CHARS)
            if name and name.lower() not in (t.lower() for t in terms):
                terms.append(name)
    if len(terms) >= 2:
        return {"block": "diagram", "kind": "tree", "placement": "full",
                "root": {"text": _fit_words(root, _TREE_ROOT_CHARS), "role": "highlight"},
                "branches": [{"text": t} for t in terms[:4]]}

    # Roadmap: where this scene sits in the whole lesson. Always drawable.
    if len(scene_titles) >= 2:
        # The tree holds 4 branches; slide a window of 4 so the current scene
        # is always on it (the summary scene is usually the 5th).
        here = scene_titles.index(scene_title) if scene_title in scene_titles else 0
        start = min(max(0, here - 1), max(0, len(scene_titles) - 4))
        branches = []
        for i, t in enumerate(scene_titles[start:start + 4], start):
            branch: dict = {"text": _fit_words(t, _TREE_BRANCH_CHARS)}
            if i == here:
                branch["role"] = "highlight"
            branches.append(branch)
        title = _fit_words(_QUESTION_LEAD.sub("", lesson_title).strip() or lesson_title, _TREE_ROOT_CHARS)
        return {"block": "diagram", "kind": "tree", "placement": "full",
                "root": {"text": title[:1].upper() + title[1:]}, "branches": branches}

    # Single-scene lesson with no bullets: the scene's own steps as a flow.
    stages = [b["text"] for s in steps for b in s["blocks"] if b.get("block") in ("para", "bullet")]
    stages = [st for st in (_lead_term(x) for x in stages) if st][:4]
    if len(stages) >= 2:
        return {"block": "diagram", "kind": "flow", "placement": "full",
                "caption": root[:70], "stages": [{"text": st} for st in stages]}
    return None


def ensure_scene_diagram(steps: list[dict], *, lesson_title: str, scene_titles: list[str]) -> bool:
    """Give a diagram-less scene one diagram built from its own content.

    Mutates `steps` (one scene's flattened steps). The diagram goes into the
    step that holds the scene's heading, right after it, so it reads as the
    slide's map and the text below elaborates on it. Returns True if added.
    """
    if not steps or any(b.get("block") == "diagram" for s in steps for b in s["blocks"]):
        return False
    scene_title = " ".join(str(steps[0].get("scene_title") or lesson_title).split())
    raw = _backfill_diagram(steps, scene_title=scene_title, lesson_title=lesson_title,
                            scene_titles=scene_titles)
    if raw is None:
        logger.warning("Scene %r has no diagram and nothing to build one from", scene_title)
        return False
    parsed = [b for b in parse_blocks(raw) if b.block == "diagram"]
    if not parsed:
        return False
    block = parsed[0].model_dump()

    target, insert_at = steps[0], 0
    for s in steps:
        idx = next((i for i, b in enumerate(s["blocks"]) if b.get("block") == "heading"), None)
        if idx is not None:
            target, insert_at = s, idx + 1
            break
    target["blocks"].insert(insert_at, block)
    logger.info("Scene %r had no diagram — backfilled a %s", scene_title, block.get("kind"))
    return True


# ── Picture floor ──────────────────────────────────────────────────────────
# Every lesson shows at least one PICTURE: a diagram whose content is drawn as
# icons (groups, picture), not boxes of words. The prompt asks for one; when the
# model still answers with only flows and trees, the most picturable of those is
# redrawn as a picture, with its labels kept and an icon found for each.

# A figure counts: it is a drawing of the thing itself, stock art or the
# model's own moving figure, and replacing it with a strip of icons to satisfy
# the floor would trade the better picture for the worse one.
_PICTORIAL_KINDS = frozenset({"groups", "picture", "figure"})
# kind -> (list field, label field, note field). Compare is left alone: its
# rows ARE the content, and a picture has no room for them.
_PICTURABLE = {
    "flow": ("stages", "text", "note"),
    "timeline": ("events", "text", "at"),
    "cycle": ("nodes", "text", None),
    "stack": ("layers", "text", "note"),
    "tree": ("branches", "text", None),
}
_LINKED_KINDS = frozenset({"flow", "timeline", "cycle"})
# Which boxes-of-words diagram gives way to a picture first: a tree or a stack
# is only labels in boxes, while a flow or a cycle carries the mechanism.
_REDRAW_ORDER = {"tree": 0, "stack": 1, "timeline": 2, "flow": 3, "cycle": 4}

# How many moving pictures (figure / picture / groups) a lesson of each length
# carries. One-scene lessons have room for one diagram.
PICTURE_FLOORS = {"micro": 1, "short": 1, "detailed": 3, "max": 4}


def picture_floor(length: str | None) -> int:
    return PICTURE_FLOORS.get(str(length or ""), 1)


def count_pictures(steps: list[dict]) -> int:
    """Moving pictures in a flattened lesson: figures, pictures and groups."""
    return sum(
        1 for s in steps for b in s.get("blocks") or []
        if isinstance(b, dict) and b.get("block") == "diagram" and b.get("kind") in _PICTORIAL_KINDS
    )


def _picture_from(labels: list[tuple[str, str | None]], *, linked: bool, caption: str | None) -> dict | None:
    """A raw picture block for (label, note) pairs, or None if fewer than two
    labels find an icon, or they all find the same one."""
    tiles, icons = [], []
    for text, note in labels[:5]:
        icon = resolve_icon(text, strict=True)
        tile: dict = {"text": text}
        if icon:
            tile["icon"] = icon
            icons.append(icon)
        if note:
            tile["note"] = note
        tiles.append(tile)
    if len(icons) < 2 or len(set(icons)) < 2 or len(icons) * 2 < len(tiles):
        return None
    raw: dict = {"block": "diagram", "kind": "picture", "placement": "full", "tiles": tiles, "linked": linked}
    if caption:
        raw["caption"] = caption
    return raw


def _as_picture(block: dict) -> dict | None:
    spec = _PICTURABLE.get(block.get("kind") or "")
    if not spec:
        return None
    field, text_key, note_key = spec
    labels = [
        (e[text_key], e.get(note_key) if note_key else None)
        for e in block.get(field) or [] if isinstance(e, dict) and e.get(text_key)
    ]
    caption = block.get("caption")
    if block.get("kind") == "tree" and isinstance(block.get("root"), dict):
        caption = caption or block["root"].get("text")
    return _picture_from(labels, linked=block["kind"] in _LINKED_KINDS, caption=caption)


def ensure_lesson_picture(steps: list[dict], *, lesson_title: str, want: int = 1) -> bool:
    """Make sure the lesson has at least `want` pictorial diagrams. Mutates
    `steps` (the flattened lesson); returns True if it had to add or redraw one.

    Redraws come first, spread over scenes that have no picture yet and taking
    trees and stacks before flows and cycles. Building a picture from the
    lesson's bare terms is the last resort, and only for a lesson with none."""
    diagrams = [(s, i, b) for s in steps for i, b in enumerate(s["blocks"]) if b.get("block") == "diagram"]
    have = sum(1 for _, _, b in diagrams if b.get("kind") in _PICTORIAL_KINDS)
    if have >= want:
        return False

    # ① Redraw the most picturable existing diagrams (most tiles with icons).
    pictured_scenes = {s.get("scene") for s, _, b in diagrams if b.get("kind") in _PICTORIAL_KINDS}
    candidates = []
    for s, i, b in diagrams:
        raw = _as_picture(b)
        if raw is None:
            continue
        score = sum(1 for t in raw["tiles"] if t.get("icon"))
        candidates.append((s.get("scene") in pictured_scenes, _REDRAW_ORDER.get(b.get("kind"), 9), -score, s, i, raw))
    candidates.sort(key=lambda c: c[:3])
    changed = False
    # First pass: one per scene that has no picture yet. Second: any left.
    for spread in (True, False):
        for _, _, _, s, i, raw in candidates:
            if have >= want:
                break
            if s["blocks"][i].get("kind") in _PICTORIAL_KINDS:
                continue
            if spread and s.get("scene") in pictured_scenes:
                continue
            parsed = [b for b in parse_blocks(raw) if b.block == "diagram"]
            if not parsed:
                continue
            old = s["blocks"][i].get("kind")
            s["blocks"][i] = parsed[0].model_dump()
            pictured_scenes.add(s.get("scene"))
            have += 1
            changed = True
            logger.info("Lesson %r was short of pictures — redrew a %s as one", lesson_title, old)
    if have >= want or changed:
        return changed

    # ② Build one from the lesson's own terms (scene titles, bullet lead terms)
    # and put it in the first scene, as a picture of what the lesson covers.
    labels: list[tuple[str, str | None]] = []
    seen_icons: set[str] = set()
    terms = [" ".join(str(s.get("scene_title") or "").split()) for s in steps]
    terms += [_lead_term(b.get("text", "")) or "" for s in steps for b in s["blocks"] if b.get("block") == "bullet"]
    for term in dict.fromkeys(t for t in terms if t):
        icon = resolve_icon(term, strict=True)
        if icon and icon not in seen_icons:
            seen_icons.add(icon)
            labels.append((_fit_words(term, 18), None))
        if len(labels) == 4:
            break
    raw = _picture_from(labels, linked=False, caption=None)
    parsed = [b for b in parse_blocks(raw) if b.block == "diagram"] if raw else []
    if not parsed:
        logger.warning("Lesson %r has %d of the %d picture(s) its length wants, and no terms to draw "
                       "another from", lesson_title, have, want)
        return False
    block = parsed[0].model_dump()
    first_scene = steps[0].get("scene")
    scene_steps = [s for s in steps if s.get("scene") == first_scene]
    scene_diagrams = [(s, i) for s in scene_steps for i, b in enumerate(s["blocks"]) if b.get("block") == "diagram"]
    if len(scene_diagrams) >= SCENE_MAX_DIAGRAMS:
        # Full scene: the picture takes the place of its first non-figure
        # diagram (a figure is real art already; a tree of words is not).
        for s, i in scene_diagrams:
            if s["blocks"][i].get("kind") != "figure":
                s["blocks"][i] = block
                break
        else:
            return False
    else:
        target, at = scene_steps[0], 0
        for s in scene_steps:
            idx = next((i for i, b in enumerate(s["blocks"]) if b.get("block") == "heading"), None)
            if idx is not None:
                target, at = s, idx + 1
                break
        target["blocks"].insert(at, block)
    logger.info("Lesson %r had no picture — built one from its terms", lesson_title)
    return True


def validate_and_flatten_v2(
    data: dict, *, text_budget: int = SCENE_MAX_TEXT_BLOCKS,
    diagram_budget: int = SCENE_MAX_DIAGRAMS, picture_floor: int = 1,
) -> dict:
    """Validate a v2 (semantic blocks) lesson and flatten scenes into steps.

    Lenient by design: repairable blocks are coerced, unrepairable ones are
    dropped with a warning (see backend/models/lesson.py). Enforces per-scene
    content budgets by truncation so the board can always fit everything.

    `text_budget` is the per-scene text-block allowance; teaching-only lessons
    pass the larger SCENE_MAX_TEXT_BLOCKS_TEACH_ONLY. The diagram budget is
    fixed — diagrams are the vertical-space bottleneck either way.
    """
    if not isinstance(data, dict):
        raise ValueError("Lesson must be a JSON object")
    if not isinstance(data.get("title"), str) or not data["title"]:
        raise ValueError("Lesson must have a non-empty 'title' string")

    scenes = data.get("scenes")
    if not isinstance(scenes, list) or not scenes:
        # Tolerate a flat "steps" list by wrapping it in a single scene.
        steps = data.get("steps")
        if not isinstance(steps, list) or not steps:
            raise ValueError("Lesson must have 'scenes' array or 'steps' array")
        scenes = [{"scene_title": data["title"], "steps": steps}]

    scene_titles = [
        " ".join(s["scene_title"].split())
        for s in scenes
        if isinstance(s, dict) and isinstance(s.get("scene_title"), str) and s["scene_title"].strip()
    ]
    flat_steps: list[dict] = []
    scene_count = 0
    for si, scene in enumerate(scenes):
        if not isinstance(scene, dict):
            raise ValueError(f"Scene {si} must be an object")
        scene_title = scene.get("scene_title", f"Scene {si + 1}")
        scene_steps = scene.get("steps")
        if not isinstance(scene_steps, list) or not scene_steps:
            raise ValueError(f"Scene {si} must have a non-empty 'steps' array")

        scene_text_budget = text_budget
        scene_diagram_budget = diagram_budget
        scene_has_content = False
        scene_flat: list[dict] = []
        # Stages of figures the model drew itself in this scene, so a later
        # step's `animate` can name one.
        scene_states: dict[str, str] = {}
        for step in scene_steps:
            if isinstance(step, dict):
                scene_states.update(live_states(step.get("blocks")))
        for sj, step in enumerate(scene_steps):
            if not isinstance(step, dict):
                raise ValueError(f"Scene {si}, step {sj} must be an object")
            if not isinstance(step.get("narration"), str) or not step["narration"].strip():
                step["narration"] = f"Let's continue with {scene_title}."
                logger.warning("Scene %d, step %d missing narration — using fallback", si, sj)

            # Drives an animated figure (a rig). Models sometimes write it on
            # the figure block instead of the step; hoisted from there, with the
            # figure's glyph as the target, when the step itself has none.
            animate = (
                clean_animate(step.get("animate"), extra_states=scene_states)
                if step.get("animate") is not None else None
            )
            blocks = []
            for raw_block in step.get("blocks") or []:
                if animate is None and isinstance(raw_block, dict) and raw_block.get("animate") is not None:
                    animate = clean_animate(raw_block.get("animate"), raw_block.get("glyph"), scene_states)
                # One raw block may parse to several blocks (a degraded typed
                # diagram becomes salvage bullets), hence the inner loop.
                for block in parse_blocks(raw_block):
                    if block.block == "diagram":
                        if scene_diagram_budget <= 0:
                            logger.warning("Scene %d over diagram budget — dropping extra diagram", si)
                            continue
                        scene_diagram_budget -= 1
                    else:
                        if scene_text_budget <= 0:
                            logger.warning("Scene %d over text budget — dropping extra %s", si, block.block)
                            continue
                        scene_text_budget -= 1
                    blocks.append(block.model_dump())

            scene_has_content = scene_has_content or bool(blocks)
            flat = {
                "narration": step["narration"],
                "blocks": blocks,
                "draws": [],  # kept for renderer compatibility
                "scene": scene_count,
                "scene_title": scene_title,
            }
            if animate is not None:
                flat["animate"] = animate
            scene_flat.append(flat)

        if not scene_has_content:
            logger.warning("Scene %d has no drawable blocks — skipping scene", si)
            continue
        if scene_diagram_budget == diagram_budget and diagram_budget > 0:
            ensure_scene_diagram(scene_flat, lesson_title=data["title"], scene_titles=scene_titles)
        flat_steps.extend(scene_flat)
        scene_count += 1

    if not flat_steps:
        raise ValueError("Lesson has no scenes with drawable content")
    if diagram_budget > 0:
        ensure_lesson_picture(flat_steps, lesson_title=data["title"], want=max(1, picture_floor))

    return {
        "title": data["title"],
        "scene_count": scene_count,
        "steps": flat_steps,
        "dsl_version": 2,
    }


def _lesson_has_blocks(data: dict) -> bool:
    """Detect the v2 format regardless of which prompt actually ran."""
    if not isinstance(data, dict):
        return False
    scenes = data.get("scenes")
    step_lists = [s.get("steps") for s in scenes if isinstance(s, dict)] if isinstance(scenes, list) else []
    step_lists.append(data.get("steps"))
    for steps in step_lists:
        if not isinstance(steps, list):
            continue
        for step in steps:
            if isinstance(step, dict) and isinstance(step.get("blocks"), list):
                return True
    return False


def validate_lesson(
    data: dict, *, text_budget: int = SCENE_MAX_TEXT_BLOCKS,
    diagram_budget: int = SCENE_MAX_DIAGRAMS, picture_floor: int = 1,
) -> dict:
    """Dispatch to the v2 or legacy validator based on the payload's shape, so a
    model that ignores the active prompt's format still renders correctly."""
    if _lesson_has_blocks(data):
        return validate_and_flatten_v2(
            data, text_budget=text_budget, diagram_budget=diagram_budget, picture_floor=picture_floor,
        )
    return validate_and_flatten(data)


# Steers how many scenes the lesson agent produces. "short" overrides the system
# prompt's "EXACTLY 3-4 scenes" rule down to a single scene.
#
# These strings stay QUIZ-NEUTRAL on purpose: they are also used for teaching-only
# lessons, where promising the model a quiz would steer content toward quizzable
# facts. Anything quiz- or teaching-specific belongs in TEACH_ONLY_DIRECTIVE below.
LENGTH_INSTRUCTIONS = {
    "micro": (
        "LESSON LENGTH = VERY SHORT (fast demo / testing) — this OVERRIDES the scene-count rule in the system prompt:\n"
        "- Produce EXACTLY 1 scene. That single scene is the ENTIRE lesson (ignore the '3-4 scenes' rule).\n"
        "- Use 2 short steps so the idea has a clear beginning and a proper finish — a COMPLETE, self-contained mini-lesson.\n"
        "- Teach only the core idea: a heading, ONE simple diagram (a figure glyph, or a moving picture when the idea has things to picture; otherwise a flow) and a few SHORT blocks. No separate summary scene, no tangents.\n"
        "- CRITICAL: every narration and every block must be a COMPLETE sentence — never stop mid-thought or trail off. "
        "The explanation must fully finish before the lesson ends.\n"
        "- The learner gets one quick but COMPLETE explanation."
    ),
    "short": (
        "LESSON LENGTH = SHORT — this OVERRIDES the scene-count rule in the system prompt:\n"
        "- Produce EXACTLY 1 scene. That single scene is the ENTIRE lesson (ignore the '3-4 scenes' rule).\n"
        "- Teach only the core idea: the essential definition plus the one key mechanism or example. "
        "No background tangents and NO separate summary scene.\n"
        "- Keep it tight: 2-3 steps total, a heading and a few short blocks "
        "and EXACTLY ONE diagram — the kind that fits the content best, a figure glyph if it is a physical object, "
        "otherwise a moving picture when the idea has things to picture).\n"
        "- The learner wants a quick, focused explanation — do NOT expand into more scenes."
    ),
    "detailed": (
        "LESSON LENGTH = DETAILED:\n"
        "- Produce a full 3-4 scene lesson exactly as the scene-structure rules describe, ending with a summary scene.\n"
        "- MOVING PICTURES: at least 3 across the lesson (figures, pictures or groups), in different scenes."
    ),
    # MAX is not "more detailed". Breadth is identical to detailed — same scene
    # count, same text budget. What changes is FIDELITY: the board gets a third
    # diagram per scene and is pushed toward drawing the real object rather than
    # describing it. It is the only tier that spends its extra budget on the
    # picture instead of on more words.
    "max": (
        "LESSON LENGTH = MAX:\n"
        "- Produce a full 3-4 scene lesson exactly as the scene-structure rules describe, ending with a summary scene.\n"
        "- BUDGET override: up to 3 diagrams per scene instead of 2.\n"
        "- Prefer a DIAGRAM wherever the idea is visual. If the topic involves a real physical "
        "object, draw it with a figure + glyph instead of describing it in prose.\n"
        "- Label MORE parts on a figure: name every part the narration actually mentions, up to 10.\n"
        "- MOVING PICTURES: at least 4 across the lesson (figures, pictures or groups), at least one in every "
        "scene that has things to picture. Tables, trees and stacks are boxes of words: they come second.\n"
        "- FLOOR, not just a ceiling: every scene, the closing summary included, carries AT LEAST one diagram, "
        "and the scene holding the main mechanism carries 2-3. A max lesson with a text-only mechanism scene "
        "has spent its budget on the wrong thing.\n"
        "- More picture means MORE talking, not less. Every diagram gets walked out loud: what it shows, "
        "then each part/stage/axis in the order it is drawn. A diagram the narration does not read out is "
        "a diagram the learner never actually gets taught, and it also leaves the board too briefly to "
        "read \u2014 the lesson advances when the narration ends.\n"
        "- Spend that walk across STEPS, not in one paragraph: the step that draws the diagram takes the "
        "first part of it, then narration-only steps (\"blocks\": []) take the rest while it is still on "
        "the board. Scenes here run to 5-6 steps for that reason (this replaces the 2-4 steps above).\n"
        "- A COMPARE table is never self-explanatory, and it is the clearest case for that split: draw it, "
        "name the columns, then give each ROW its own step, contrasting the columns on it "
        "(\"first, the mechanism: ionic transfers an electron outright, covalent shares a pair\"), "
        "and close on the single difference that matters most. "
        "Give every column the SAME number of rows, with row i answering the same question in each column. "
        "The board draws AT MOST 4 rows: a table of 4 rows walked properly beats a table of 6 whose last "
        "two were dropped before the learner ever saw the rows the narration is talking about."
    ),
}

# Appended to the lesson agent's USER turn when the learner opted out of the quiz.
# It has to live in the user turn, not the system prompt: _lesson_runners is built
# once at import with ACTIVE_DSL_PROMPT baked in, so the system prompt cannot vary
# per request. Same trick LENGTH_INSTRUCTIONS already uses to override scene count.
TEACH_ONLY_DIRECTIVE = (
    "TEACHING-ONLY MODE — no quiz follows this lesson, so the explanation itself must do all the work. "
    "This OVERRIDES the matching rules in the system prompt:\n"
    "- The learner is NOT tested afterwards. Nothing may be deferred to 'they'll catch it in the quiz' — "
    "every idea has to land inside the lesson.\n"
    "- Spend the freed effort on EXPLAINING, not on covering more ground. Same topic, deeper treatment.\n"
    "- Use MORE steps per scene: 3-5 instead of 2-4. Narration-only steps (\"blocks\": []) are encouraged — "
    "use them to work through an example, unpack the WHY behind a mechanism, or correct a misconception.\n"
    "- Narration is the main teaching channel and may be longer here: 2-4 sentences per step instead of 1-2. "
    "Explain causes, not just names. Include one concrete worked example per scene where it helps.\n"
    "- Name the misconception learners actually hold about this topic, then correct it "
    "(a para with \"strike\" for the myth, immediately followed by the correction).\n"
    "- Give a memory hook or mnemonic for the hardest idea in the lesson.\n"
    "- BUDGET override: up to 11 text blocks per scene. Diagrams stay capped at 2 — "
    "they consume the most vertical space on the board."
)

# Only for length=detailed: micro/short exist as cheap demos, so teaching-only
# deepens them in place rather than growing them. Length controls BREADTH,
# teaching-only controls DEPTH — the two knobs stay independent.
TEACH_ONLY_DETAILED_EXTRA = (
    "\n- Scene count: produce 4-5 scenes. The extra scene goes to a worked example or to the step most "
    "learners get wrong; the final scene must genuinely consolidate — restate the through-line, "
    "not a bare bullet dump."
)


# ── Cache fingerprints ─────────────────────────────────────────────
# A hash of everything that shapes a generation, mixed into the cache key so
# editing any prompt — or switching model — invalidates the entries it produced.
# Derived from the prompt TEXT rather than a hand-bumped version constant: a
# constant nobody remembers to bump is exactly how a cache ends up serving an
# obsolete lesson format forever, with no error to notice.
#
# Model names are included on purpose. Upgrading GEMINI_LESSON_MODEL for better
# lessons must not keep serving the weaker model's cached output.
def _fingerprint(*parts: str) -> str:
    return hashlib.sha256("\x1f".join(parts).encode("utf-8")).hexdigest()[:16]


RESEARCH_FINGERPRINT = _fingerprint(RESEARCH_PROMPT, GEMINI_RESEARCH_MODEL)
LESSON_FINGERPRINT = _fingerprint(
    ACTIVE_DSL_PROMPT,
    QUIZ_GENERATION_PROMPT,
    GEMINI_LESSON_MODEL,
    GEMINI_LESSON_MODEL_DOWNGRADE,
    GEMINI_QUIZ_MODEL,
    repr(sorted(AGE_GROUP_GUIDELINES.items())),
    repr(sorted(DIFFICULTY_GUIDELINES.items())),
    repr(sorted(LENGTH_INSTRUCTIONS.items())),
    TEACH_ONLY_DIRECTIVE,
    TEACH_ONLY_DETAILED_EXTRA,
)


logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(name)s] %(levelname)s: %(message)s")

# ADK logs a full traceback at ERROR every time an LLM call raises (e.g. a 429/503),
# even though we catch it and rotate keys / fall back. Quiet that node-level noise
# so the console stays readable during a demo — our own [GEMINI]/[FALLBACK]
# warnings already report what happened.
for _noisy in (
    "google_adk.google.adk.workflow._node_runner",
    "google_adk.google.adk.runners",
):
    logging.getLogger(_noisy).setLevel(logging.CRITICAL)


class ResearchResult(dict):
    """What the research stage hands the lesson stage.

    A plain dict (so it crosses the A2A boundary as JSON unchanged) with:
    text, grounded, cached, model, ms, facts.
    """


async def run_research(
    topic: str,
    *,
    age_group: str = "18-25",
    difficulty: str = "beginner",
    language: str = "english",
    length: str = "detailed",
    web_search: bool = True,
    request_id: str = "",
    claude_model: str | None = None,
    trace=None,
    progress: ProgressSink | None = None,
) -> ResearchResult:
    """Step 1 of a lesson: gather facts about the topic, grounded in a web search.

    Runs the provider ladder (Claude with web search, then Gemini with Google
    Search, then Groq/DO without grounding, then the ungrounded stub), caches
    grounded research by topic, records usage, and emits the `research` stage
    and `facts` events on `progress`.

    This is the whole job of the research agent (backend/a2a_agents/research_agent.py);
    generate_lesson calls it in-process when no research agent is reachable.
    """
    if claude_model is None:
        claude_model = resolve_claude_model(length=length, web_search=web_search)
    user_id = "system"

    def stage(name: str, status: str, **extra) -> None:
        safe_emit(progress, {"type": "stage", "stage": name, "status": status, **extra})

    # Deliberately audience-free. Facts about a topic do not change with the
    # reader's age — only their presentation does, and that is the lesson agent's
    # job (it already receives age_guide and diff_guide). Keeping research neutral
    # makes one grounded search serve every age/difficulty/language/length variant
    # of the topic instead of one, which is where most of the saving comes from.
    research_prompt_text = f"Research this topic for an educational lesson: {topic}"
    research_cache_key = research_key(topic, RESEARCH_FINGERPRINT)

    t1 = time.time()
    stage("research", "start", web_search=web_search)
    research_text = ""
    event_count = 0
    research_usage = None
    fallback_research_usage = None
    research_cached = False
    claude_research_grounded = False
    if length == "micro":
        # Fast demo/testing path: skip the heavy web-research agent entirely — it
        # is the biggest latency and token sink, and a micro lesson needs no
        # exhaustive diagram checklist. The lesson agent teaches the core idea
        # directly from the topic (lesson-level safety settings still apply).
        research_text = UNGROUNDED_RESEARCH_STUB.format(topic=topic)
        logger.info("[RESEARCH] Skipped (length=micro) — lightweight stub, no web grounding")
    else:
        research_text = await get_research(research_cache_key) or ""
        research_cached = bool(research_text)

        if research_cached:
            logger.info(
                "[RESEARCH] Cache hit (%d chars) — skipped web grounding, saved the "
                "per-prompt search fee", len(research_text),
            )
        elif not web_search:
            # Learner turned search OFF. Research is the most expensive stage by
            # a wide margin — a grounded run bills ~150k input tokens plus a
            # per-search fee, against the lesson call's ~5k — so for a topic the
            # model already knows cold, paying for it buys little. The lesson
            # agent teaches from its own knowledge, exactly as on the micro path.
            #
            # The cache lookup above still ran: research already paid for on an
            # earlier request is free to reuse and fires no search, so "off"
            # means "spend nothing new", not "refuse what is already here".
            research_text = UNGROUNDED_RESEARCH_STUB.format(topic=topic)
            logger.info(
                "[RESEARCH] Skipped (web search off) — lightweight stub, no tokens spent"
            )
        else:
            logger.info("[RESEARCH] Starting research agent...")
            # Rung 1 — Claude, with Anthropic's server-side web search. It leads the
            # chain, so the grounding has to come with it: without the search tool
            # every lesson would be built from recollection alone.
            if not _GROQ_FIRST:
                try:
                    research_text, fallback_research_usage = await generate_research_fallback(
                        topic=topic, age_group=age_group, difficulty=difficulty,
                        rungs="claude", web_search=True, model=claude_model,
                    )
                    claude_research_grounded = bool(research_text.strip())
                except Exception as e:
                    logger.warning("[RESEARCH] Claude research failed: %s — trying Gemini", e)

            # Rung 2 — Gemini, which carries Google Search grounding of its own.
            if not research_text.strip():
                try:
                    research_text, research_usage, event_count = await _drive_gemini(
                        _research_runners,
                        user_id=user_id,
                        content=types.Content(parts=[types.Part(text=research_prompt_text)]),
                        progress_label="RESEARCH",
                        t0=t1,
                    )
                    # Claude answered emptily and Gemini rescued it: drop Claude's
                    # usage or _summarize_usage reports the wrong model, since it
                    # reads the fallback dict before the Gemini one.
                    fallback_research_usage = None
                except Exception as e:
                    logger.warning("[RESEARCH] Gemini research failed (all keys): %s — trying Groq", e)

            # Groq-first mode skips Claude everywhere to save cost, but Groq cannot
            # search the web. The learner asked for search, and Gemini's grounded
            # quota is spent: Claude's web search is the only grounded answer left,
            # so it gets a turn before research quietly goes ungrounded.
            if not research_text.strip() and _GROQ_FIRST:
                try:
                    research_text, fallback_research_usage = await generate_research_fallback(
                        topic=topic, age_group=age_group, difficulty=difficulty,
                        rungs="claude", web_search=True, model=claude_model,
                    )
                    claude_research_grounded = bool(research_text.strip())
                except Exception as e:
                    logger.warning("[RESEARCH] Claude research failed: %s — trying Groq (no web search)", e)

            # Rung 3 — Groq (and DO if enabled). No grounding on either.
            if not research_text.strip():
                try:
                    research_text, fallback_research_usage = await generate_research_fallback(
                        topic=topic, age_group=age_group, difficulty=difficulty,
                        rungs="openai",
                    )
                except Exception as e:
                    # Every provider is down (Groq rate-limited, DO out of credit,
                    # …). Research is an ENRICHMENT step: the lesson agent can
                    # still teach from the model's own knowledge. Degrade to the
                    # same stub the micro path uses rather than failing the whole
                    # request with whichever raw provider error came back — that
                    # is how a Gemini outage used to reach the learner as
                    # "HTTP Error 402: Payment Required".
                    logger.warning(
                        "[RESEARCH] All fallback providers failed (%s) — continuing "
                        "ungrounded from the topic alone", e,
                    )
                    research_text = UNGROUNDED_RESEARCH_STUB.format(topic=topic)

            # Only GROUNDED research is cached — Claude with web search, or Gemini
            # with Google Search. Ungrounded Groq/DO research is a degraded
            # substitute, and storing it would pin the weaker result in front of
            # every later request for this topic.
            if (research_usage or claude_research_grounded) and research_text.strip():
                await put_research(research_cache_key, topic, research_text)

    research_ms = (time.time() - t1) * 1000
    research_usage_dict, research_model, research_token_log = _summarize_usage(research_usage, fallback_research_usage)
    logger.info("[RESEARCH] Done in %.1fs — %d events, %d chars%s", research_ms / 1000, event_count, len(research_text), research_token_log)
    # Grounding with Google Search is billed per grounded PROMPT ($35/1k), not
    # per token, and it dwarfs this call's token cost. Only the Gemini research
    # runner carries the search tool — the micro stub short-circuits before any
    # call, and the fallback providers have no grounding — so a usage_metadata
    # object here is exactly the "a grounded call happened" signal.
    await record_agent_run(
        request_id, "topic_researcher", topic, language, research_usage_dict, research_ms,
        used_fallback=not claude_research_grounded,
        model=research_model or GEMINI_RESEARCH_MODEL,
        grounded_prompts=1 if research_usage else 0,
        cache_status="research_hit" if research_cached else "miss",
    )

    trace_agent_call(
        trace,
        agent_name="topic_researcher",
        input_text=research_prompt_text,
        output_text=research_text[:5000],
        latency_ms=research_ms,
        metadata={
            "age_group": age_group,
            "difficulty": difficulty,
            "event_count": event_count,
            "used_fallback": not claude_research_grounded,
            "from_cache": research_cached,
        },
        usage=research_usage_dict,
    )



    # The stub is not research — only real findings become "did you know" cards.
    grounded = claude_research_grounded or research_cached or bool(research_usage)
    stage("research", "done", ms=round(research_ms), skipped=not grounded)
    facts = research_facts(research_text) if grounded else []
    if facts:
        safe_emit(progress, {"type": "facts", "items": facts})
    return ResearchResult(
        text=research_text,
        grounded=grounded,
        cached=research_cached,
        model=research_model or GEMINI_RESEARCH_MODEL,
        ms=round(research_ms),
        facts=facts,
    )


ResearchFn = Callable[..., "Awaitable[ResearchResult]"]
ReviewFn = Callable[..., "Awaitable[dict]"]


async def generate_lesson(
    topic: str,
    name: str = "Learner",
    age_group: str = "18-25",
    difficulty: str = "beginner",
    language: str = "english",
    length: str = "detailed",
    include_quiz: bool = True,
    web_search: bool = True,
    trace=None,
    progress: ProgressSink | None = None,
    research_fn: "ResearchFn | None" = None,
    request_id: str | None = None,
    review_fn: "ReviewFn | None" = None,
) -> dict:
    """Generate a whiteboard lesson: research with web grounding, then generate structured lesson.

    `progress`, when given, receives live events (see backend/lesson_progress.py)
    for the loading screen. It is called on the event loop thread only.
    """
    user_id = "system"
    loop = asyncio.get_running_loop()

    def stage(name: str, status: str, **extra) -> None:
        safe_emit(progress, {"type": "stage", "stage": name, "status": status, **extra})
    request_id = request_id or str(uuid.uuid4())
    t0 = time.time()

    # ── Cache lookup ─────────────────────────────────────────────
    # Before any agent runs: an identical ask costs nothing and returns in ms.
    bucket = name_bucket(name, topic)
    key_args = dict(
        topic=topic,
        age_group=age_group,
        difficulty=difficulty,
        language=language,
        length=length,
        include_quiz=include_quiz,
        dsl_version=LESSON_DSL_VERSION,
        prompt_fingerprint=LESSON_FINGERPRINT,
        name_bucket_value=bucket,
    )
    cache_key = lesson_key(**key_args, web_search=web_search)
    cached_lesson = await get_lesson(cache_key)
    hit_key = cache_key
    if cached_lesson is None and not web_search:
        # A skip-search request may still be served a GROUNDED lesson already in
        # the cache. "Off" means spend nothing new, not refuse what is there, and
        # the grounded lesson is the better one — same reasoning as the research
        # cache below. Without this, making skip-search the default would strand
        # every lesson generated before it, and their narration audio with them.
        #
        # One-directional: a request that ASKED to search never accepts an
        # ungrounded lesson, so the reverse lookup does not exist.
        grounded_key = lesson_key(**key_args, web_search=True)
        cached_lesson = await get_lesson(grounded_key)
        if cached_lesson is not None:
            hit_key = grounded_key
    if cached_lesson is not None:
        hit_ms = (time.time() - t0) * 1000
        logger.info(
            "=== generate_lesson CACHE HIT === %.0fms — topic=%s bucket=%s key=%s%s",
            hit_ms, topic, bucket, hit_key[:12],
            " (grounded lesson served to a skip-search request)" if hit_key != cache_key else "",
        )
        await record_cache_hit(request_id, topic, language, hit_ms, "exact", lesson_id=hit_key)
        stage("cache", "done")
        result = personalize(cached_lesson, name)
        result["request_id"] = request_id
        # Stable content id for this lesson. The board uses it to fetch
        # pre-rendered narration audio (see backend/narration_api.py) — so it has
        # to be the key the lesson was STORED under, not the one asked for.
        result["lesson_id"] = hit_key
        result["from_cache"] = True
        return result

    age_guide = AGE_GROUP_GUIDELINES.get(age_group, AGE_GROUP_GUIDELINES["18-25"])
    diff_guide = DIFFICULTY_GUIDELINES.get(difficulty, DIFFICULTY_GUIDELINES["beginner"])
    length_directive = LENGTH_INSTRUCTIONS.get(length, LENGTH_INSTRUCTIONS["detailed"])
    if not include_quiz:
        # Folded into length_directive rather than passed separately so BOTH the
        # Gemini user turn and the Groq fallback picks it up unchanged.
        teach_directive = TEACH_ONLY_DIRECTIVE
        # max has the same breadth as detailed, so it takes the same extra scene.
        if length in ("detailed", "max"):
            teach_directive += TEACH_ONLY_DETAILED_EXTRA
        length_directive = f"{length_directive}\n\n{teach_directive}"

    # Language instruction for narration text
    lang_instruction = ""
    if language == "urdu":
        lang_instruction = (
            "\n\nLANGUAGE: Write ALL narration text in Urdu (Roman Urdu is acceptable). "
            "Scene titles should also be in Urdu. Keep technical terms in English if no Urdu equivalent exists.\n"
        )

    logger.info("=== generate_lesson START === topic=%s name=%s age=%s diff=%s lang=%s length=%s quiz=%s search=%s",
                topic, name, age_group, difficulty, language, length, include_quiz, web_search)

    # One model for the whole request — research, lesson and quiz. Resolving it
    # here rather than per call keeps the three stages on the same tier, which is
    # what the learner actually chose: a searching request is a premium request,
    # and a max-length one asks the writer for its best work.
    claude_model = resolve_claude_model(length=length, web_search=web_search)

    # ── Step 1: Research ─────────────────────────────────────
    # Deliberately audience-free (see run_research). `research_fn` is the
    # research agent over A2A when the lesson agent runs this; in-process
    # otherwise. Either way it emits the research stage and facts events.
    research = await (research_fn or run_research)(
        topic,
        age_group=age_group,
        difficulty=difficulty,
        language=language,
        length=length,
        web_search=web_search,
        request_id=request_id,
        claude_model=claude_model,
        trace=trace,
        progress=progress,
    )
    research_text = research.get("text") or ""
    if not research_text.strip():
        raise ValueError(
            "This topic isn't suitable for an educational lesson. Please choose a different topic."
        )

    # ── Step 2: Generate structured lesson ───────────────────
    personalization = (
        f"\n\nPERSONALIZATION:\n"
        f"- Address learner as {name} occasionally in narrations\n"
        f"- Adjust vocabulary and sentence complexity for age {age_group} + {difficulty}\n"
        f"- Age group style: {age_guide}\n"
        f"- Difficulty style: {diff_guide}\n"
        f"{lang_instruction}"
        f"- IMPORTANT: JSON output format must remain exactly the same"
    )

    logger.info("[LESSON] Starting lesson generation agent...")
    stage("lesson", "start")
    t2 = time.time()
    # The Claude rung streams its JSON on a worker thread; hop each event back
    # onto the loop so `progress` only ever runs there.
    watcher = LessonStreamWatcher(
        lambda event: loop.call_soon_threadsafe(safe_emit, progress, event)
    ) if progress else None
    lesson_text = ""
    event_count = 0
    lesson_usage = None
    fallback_lesson_usage = None
    claude_lesson_error = None

    # Trimmed ONCE, here, and handed to whichever rung answers. Every rung gets the
    # same facts: the Claude rung used to be called without it and wrote the lesson
    # from the topic string alone, so a grounded research run was billed in full and
    # then discarded unless Claude happened to fail.
    trimmed_research = _trim_research(research_text)

    lesson_kwargs = dict(
        topic=topic, name=name, age_group=age_group, difficulty=difficulty,
        dsl_prompt=ACTIVE_DSL_PROMPT, age_guide=age_guide, diff_guide=diff_guide,
        length_directive=length_directive, model=claude_model,
        research=trimmed_research,
    )

    if _GROQ_FIRST:
        # Rung 1 (LLM_PRIMARY=groq) — Groq gpt-oss-120b. Anything that is not a
        # parseable lesson JSON object is discarded here so Gemini gets a turn,
        # instead of the request dying on a parse error after a provider answered.
        try:
            lesson_text, fallback_lesson_usage = await generate_lesson_fallback(
                **lesson_kwargs, rungs="openai", max_rate_wait=_GROQ_MAX_RATE_WAIT,
            )
            problem = _lesson_problem(lesson_text, include_quiz, length)
            if problem:
                logger.warning(
                    "[LESSON] Groq answer rejected (%s, %d chars) — trying Gemini",
                    problem, len(lesson_text),
                )
                lesson_text, fallback_lesson_usage = "", None
        except Exception as e:
            claude_lesson_error = e
            logger.warning("[LESSON] Groq lesson failed: %s — trying Gemini", e)
    else:
        # Rung 1 — Claude. The research text is already in hand, so this rung differs
        # from the research one only in which prompt it runs.
        try:
            lesson_text, fallback_lesson_usage = await generate_lesson_fallback(
                **lesson_kwargs, rungs="claude",
                **({"on_text": watcher.feed} if watcher else {}),
            )
        except Exception as e:
            claude_lesson_error = e
            logger.warning("[LESSON] Claude lesson failed: %s — trying Gemini", e)

    # Rung 2 — Gemini, with key rotation and the model-downgrade rungs behind it.
    if not lesson_text.strip():
        try:
            lesson_text, lesson_usage, event_count = await _drive_gemini(
                _lesson_runners,
                user_id=user_id,
                content=types.Content(
                    parts=[types.Part(text=(
                        f"{length_directive}\n\n"
                        f"Use this research to create an accurate, up-to-date lesson:\n\n"
                        f"---RESEARCH---\n{trimmed_research}\n---END RESEARCH---\n\n"
                        f"Create a visual whiteboard lesson about: {topic}"
                        f"{personalization}"
                    ))]
                ),
                progress_label="LESSON",
                t0=t2,
                on_text=watcher.feed if watcher else None,
            )
            fallback_lesson_usage = None  # Gemini answered — don't report Claude's usage
        except Exception as e:
            logger.warning("[LESSON] Gemini lesson runner failed (all keys): %s — trying Groq", e)

    # Rung 3 — Groq (and DO if enabled). Already tried first in groq mode.
    if not lesson_text.strip():
        if _GROQ_FIRST:
            # Gemini failed too. Groq most likely only handed off because of a
            # rate-limit window, so go back and wait it out this time.
            logger.warning("[LESSON] Gemini failed after Groq hand-off — retrying Groq, waiting out its limit")
        lesson_text, fallback_lesson_usage = await generate_lesson_fallback(
            **lesson_kwargs, rungs="openai",
        )

    lesson_ms = (time.time() - t2) * 1000
    lesson_usage_dict, lesson_model, lesson_token_log = _summarize_usage(lesson_usage, fallback_lesson_usage)
    logger.info("[LESSON] Done in %.1fs — %d events, %d chars%s", lesson_ms / 1000, event_count, len(lesson_text), lesson_token_log)
    await record_agent_run(
        request_id, "lesson_generator", topic, language, lesson_usage_dict, lesson_ms,
        used_fallback=bool(claude_lesson_error),
        model=lesson_model or GEMINI_LESSON_MODEL,
    )

    # ── Parse & validate ─────────────────────────────────────
    lesson_text = strip_fences(lesson_text)

    # Safety block: Gemini returned empty or a refusal instead of JSON
    if not lesson_text.strip() or lesson_text.strip().startswith("I cannot"):
        logger.warning("[SAFETY] Lesson agent returned empty/refusal for topic: %s", topic)
        raise ValueError(
            "This topic isn't suitable for an educational lesson. Please choose a different topic."
        )

    try:
        data = json.loads(lesson_text)
    except json.JSONDecodeError as e:
        lesson_prompt = f"Create a visual whiteboard lesson about: {topic}"
        trace_agent_call(
            trace,
            agent_name="lesson_generator",
            input_text=lesson_prompt,
            output_text=lesson_text[:2000],
            latency_ms=lesson_ms,
            error=f"JSON parse error: {e}",
            usage=lesson_usage_dict,
        )
        logger.error("[PARSE] Failed to parse JSON: %s — first 500 chars: %s", e, lesson_text[:500])
        raise ValueError(f"Failed to parse lesson JSON: {e}")

    result = validate_lesson(
        data,
        text_budget=SCENE_MAX_TEXT_BLOCKS if include_quiz else SCENE_MAX_TEXT_BLOCKS_TEACH_ONLY,
        diagram_budget=SCENE_MAX_DIAGRAMS_FIDELITY if length == "max" else SCENE_MAX_DIAGRAMS,
        picture_floor=picture_floor(length),
    )
    if watcher:
        # Whatever rung answered, the plan is now final. A non-streaming rung
        # (Gemini, Groq) fills the whole board plan here; a streamed one just
        # gets its last few items.
        watcher.finish(lesson_text)
        # Streamed events hop onto the loop via call_soon_threadsafe; yield once so
        # they all go out before "lesson done" does.
        await asyncio.sleep(0)
    stage("lesson", "done", ms=round(lesson_ms), scenes=result.get("scene_count", 1))

    lesson_prompt = f"Create a visual whiteboard lesson about: {topic}"
    trace_agent_call(
        trace,
        agent_name="lesson_generator",
        input_text=lesson_prompt,
        output_text=lesson_text[:5000],
        latency_ms=lesson_ms,
        metadata={"steps_count": len(result["steps"]), "scene_count": result.get("scene_count", 1)},
        usage=lesson_usage_dict,
    )

    # Objects the lesson wanted a picture of and the library lacks get a moving
    # figure drawn now, alongside the quiz, so it usually costs no extra wait.
    live_task = asyncio.create_task(attach_live_glyphs(result, topic))

    # The research agent checks the narration against its own findings while the
    # quiz is being written, so the check costs no extra wait. Only grounded
    # research is worth checking against (the stub is not facts).
    review_task = None
    if review_fn is not None and research.get("grounded"):
        from backend.fact_check import narration_lines

        review_task = asyncio.create_task(review_fn(
            topic=topic, research=research_text, lines=narration_lines(result),
            language=language, request_id=request_id,
        ))

    # ── Step 3: Generate quizzes ────────────────────────
    # Teaching-only lessons skip this agent entirely — that is the token and
    # latency budget the deeper explanation above is paid for with.
    if include_quiz:
        stage("quiz", "start")
        try:
            quizzes = await generate_quizzes(
                result, difficulty, trace, request_id=request_id, topic=topic,
                language=language, claude_model=claude_model,
            )
            result["quizzes"] = quizzes
        except Exception as e:
            logger.warning("[QUIZ] Quiz generation failed, continuing without quizzes: %s", e)
            result["quizzes"] = []
        stage("quiz", "done", count=len(result["quizzes"]))
    else:
        logger.info("[QUIZ] Skipped (teaching-only lesson)")
        result["quizzes"] = []

    await live_task  # has its own deadline and never raises

    if review_task is not None:
        from backend import config as _config
        from backend.fact_check import apply_corrections

        try:
            review = await asyncio.wait_for(review_task, timeout=_config.FACT_CHECK_WAIT_SECONDS)
            fixed = apply_corrections(result, review)
            if fixed:
                logger.info("[CHECK] %d narration line(s) corrected against the research", fixed)
        except TimeoutError:
            logger.warning("[CHECK] fact-check still running after the quiz + %.0fs; lesson kept as written",
                           _config.FACT_CHECK_WAIT_SECONDS)
        except Exception as e:  # noqa: BLE001 - a failed check leaves the lesson as written
            logger.warning("[CHECK] fact-check failed, lesson kept as written: %s", e)

    # Lets the admin dashboard and session recordings tell "learner opted out"
    # apart from "quiz generation failed" — both leave quizzes empty.
    result["include_quiz"] = include_quiz
    # Whether the facts came from a web search, so a caller who asked for one
    # can tell when every search provider was down and the lesson was written
    # from the model's own knowledge instead.
    result["research"] = {
        "web_search": bool(web_search),
        "grounded": bool(research.get("grounded")),
        "cached": bool(research.get("cached")),
        "model": research.get("model") if research.get("grounded") else None,
    }

    logger.info("=== generate_lesson DONE === total %.1fs, %d steps, %d quizzes",
                time.time() - t0, len(result["steps"]), len(result.get("quizzes", [])))

    # ── Cache store ──────────────────────────────────────────────
    # Stored with the learner's name swapped for a placeholder when the name is
    # safely swappable (bucket "*"); otherwise the entry stays in that name's own
    # bucket and is kept verbatim. Written before request_id is attached so the
    # cached copy never replays another request's id.
    # A lesson whose quiz failed is NOT cached: otherwise every later ask for
    # this topic would replay it quiz-less instead of trying the quiz again.
    quiz_failed = include_quiz and not result.get("quizzes")
    # Search was asked for but every search provider failed, so this lesson is
    # ungrounded. Stored under the asked-for key it would answer every later
    # search request from cache and research would never be retried; it is
    # exactly a no-search lesson, so it is stored as one. (Micro lessons skip
    # research by design and keep their key.)
    if web_search and length != "micro" and not research.get("grounded"):
        cache_key = lesson_key(**key_args, web_search=False)
        logger.warning("[CACHE] %r asked for web search but research is ungrounded — stored as a "
                       "no-search lesson so the next search request researches again", topic)
    if quiz_failed:
        logger.warning("[CACHE] Not caching %r — quiz generation failed", topic)
    else:
        await put_lesson(
            cache_key,
            depersonalize(result, name) if bucket == "*" else result,
            {
                "topic": topic,
                "topic_normalized": normalize_topic(topic),
                "age_group": age_group,
                "difficulty": difficulty,
                "language": language,
                "length": length,
                "include_quiz": include_quiz,
                "name_bucket": bucket,
                "prompt_fingerprint": LESSON_FINGERPRINT,
                "dsl_version": LESSON_DSL_VERSION,
                # The request that made it, so the admin dashboard can open this
                # lesson from its usage row. Never served: lesson_api exposes only
                # _META_FIELDS and a cache hit replays doc["lesson"].
                "source_request_id": request_id,
            },
        )

    # Expose the request id so the frontend can link session recordings to the
    # token-usage rows on the admin dashboard (usage_events share this id).
    result["request_id"] = request_id
    result["lesson_id"] = cache_key
    result["from_cache"] = False
    return result


ANSWER_LABELS = ("A", "B", "C", "D")
_DIFFICULTIES = {"easy", "medium", "hard"}


def coerce_correct(question: dict) -> str | None:
    """Recover which option is the right one, however the model wrote it.

    The field is specified as a bare "A".."D" and is usually exactly that. The
    shapes handled below are what the other runs produce, in falling order of
    confidence — and every one of them used to cost the learner ALL of their
    quizzes, because one unreadable answer raised out of the whole batch.

    Deliberately narrow. "medium" contains a D and "background" an A and a B, so
    fishing letters out of arbitrary prose would confidently invent an answer —
    worse than dropping the question, because it marks a right answer wrong.
    """
    raw = question.get("correct")
    options = question.get("options") if isinstance(question.get("options"), list) else []

    if isinstance(raw, str):
        text = raw.strip()
        # "B" / "b" / "B)" / "(C)" / "Option B" / "Answer: D"
        words = [w.strip("().:") for w in text.upper().split()]
        for candidate in words[-1:] + words[:1]:
            if candidate in ANSWER_LABELS:
                return candidate
        # The answer written out in full instead of labelled.
        for opt in options:
            if (isinstance(opt, dict) and isinstance(opt.get("text"), str)
                    and opt["text"].strip().casefold() == text.casefold()
                    and opt.get("label") in ANSWER_LABELS):
                return opt["label"]
        if text.isdigit():
            raw = int(text)

    # A 0-based index into the options, the other common JSON convention.
    if isinstance(raw, int) and not isinstance(raw, bool) and 0 <= raw <= 3:
        return ANSWER_LABELS[raw]

    # `correct` and `difficulty` written into each other's slot — the real case
    # that produced `"correct": "medium"` and cost a lesson every checkpoint.
    neighbour = question.get("difficulty")
    if (isinstance(neighbour, str) and neighbour.strip().upper() in ANSWER_LABELS
            and isinstance(question.get("correct"), str)
            and question["correct"].strip().lower() in _DIFFICULTIES):
        question["difficulty"] = question["correct"].strip().lower()
        return neighbour.strip().upper()

    return None


def _validate_quiz(quiz, qi: int, scene_count: int, expected_dist: list[str]) -> dict:
    """One checkpoint, or a ValueError naming what is wrong with it."""
    if not isinstance(quiz, dict):
        raise ValueError(f"Quiz {qi} must be an object")
    scene = quiz.get("scene")
    if not isinstance(scene, int) or scene < 0 or scene >= scene_count:
        raise ValueError(f"Quiz {qi} has invalid scene index {scene}")

    questions = quiz.get("questions")
    if not isinstance(questions, list) or len(questions) != 3:
        raise ValueError(f"Quiz {qi} must have exactly 3 questions, got {len(questions) if isinstance(questions, list) else 'non-list'}")

    for qj, q in enumerate(questions):
        if not isinstance(q, dict) or not isinstance(q.get("question"), str):
            raise ValueError(f"Quiz {qi}, Q{qj} must have a 'question' string")
        options = q.get("options")
        if not isinstance(options, list) or len(options) != 4:
            raise ValueError(f"Quiz {qi}, Q{qj} must have exactly 4 options")
        labels = {o.get("label") for o in options if isinstance(o, dict)}
        if labels != set(ANSWER_LABELS):
            raise ValueError(f"Quiz {qi}, Q{qj} options must have labels A, B, C, D")
        correct = coerce_correct(q)
        if correct is None:
            raise ValueError(f"Quiz {qi}, Q{qj} has invalid correct answer '{q.get('correct')}'")
        if correct != q.get("correct"):
            logger.warning("Quiz %d, Q%d: repaired correct answer %r to %r", qi, qj, q.get("correct"), correct)
        q["correct"] = correct
        # Ensure difficulty is valid, fix if needed
        if q.get("difficulty") not in _DIFFICULTIES:
            q["difficulty"] = expected_dist[qj] if qj < len(expected_dist) else "medium"
        if not isinstance(q.get("explanation"), str):
            q["explanation"] = ""

    return {
        "scene": scene,
        "scene_title": quiz.get("scene_title", f"Scene {scene + 1}"),
        "questions": questions,
    }


def validate_quizzes(
    data: dict,
    scene_count: int,
    difficulty: str,
    expected_scenes: list[int] | None = None,
) -> list:
    """Validate quiz JSON structure and difficulty distribution.

    A checkpoint that cannot be validated is DROPPED, not raised on. The caller
    turns any exception into "continuing without quizzes", so one malformed
    question used to cost the learner every checkpoint in the lesson — including
    the ones that were perfectly good.
    """
    quizzes = data.get("quizzes")
    if not isinstance(quizzes, list):
        raise ValueError("Quiz data must have a 'quizzes' array")

    if expected_scenes is not None and len(quizzes) != len(expected_scenes):
        logger.warning(
            "Expected %d quizzes (scenes %s) but got %d — will validate what we have",
            len(expected_scenes), expected_scenes, len(quizzes),
        )

    expected_dist = DIFFICULTY_DISTRIBUTIONS.get(difficulty, DIFFICULTY_DISTRIBUTIONS["beginner"])
    allowed_scenes = set(expected_scenes) if expected_scenes is not None else set(range(scene_count))

    validated = []
    for qi, quiz in enumerate(quizzes):
        if isinstance(quiz, dict) and quiz.get("scene") not in allowed_scenes:
            logger.warning(
                "Quiz %d targets scene %s which is not in expected scenes %s — skipping",
                qi, quiz.get("scene"), expected_scenes,
            )
            continue
        try:
            validated.append(_validate_quiz(quiz, qi, scene_count, expected_dist))
        except ValueError as e:
            logger.warning("[QUIZ] Dropping one checkpoint, keeping the rest: %s", e)

    return validated


def _quiz_complete(text: str, scene_count: int, difficulty: str, indices: list[int]) -> bool:
    """Whether a quiz answer has every checkpoint asked for, each one valid."""
    try:
        data = json.loads(strip_fences(text))
    except (json.JSONDecodeError, TypeError):
        return False
    if not isinstance(data, dict):
        return False
    try:
        return len(validate_quizzes(data, scene_count, difficulty, expected_scenes=indices)) == len(indices)
    except ValueError:
        return False


async def generate_quizzes(lesson_data: dict, difficulty: str, trace=None, request_id: str = "", topic: str = "", language: str = "english", claude_model: str | None = None) -> list:
    """Generate cumulative quiz checkpoints at selected scene boundaries."""
    scene_count = lesson_data.get("scene_count", 1)
    steps = lesson_data.get("steps", [])
    indices = quiz_scene_indices(scene_count)

    if not indices:
        return []

    # Build per-scene narration summaries
    scene_narrations = {}
    for step in steps:
        si = step.get("scene", 0)
        title = step.get("scene_title", f"Scene {si + 1}")
        if si not in scene_narrations:
            scene_narrations[si] = {"title": title, "narrations": []}
        scene_narrations[si]["narrations"].append(step.get("narration", ""))

    # Build cumulative checkpoint descriptions with NEW vs already-quizzed markers
    checkpoint_parts = []
    prev_checkpoint = -1
    for idx in indices:
        covered = [si for si in sorted(scene_narrations.keys()) if si <= idx]
        coverage_text = []
        for si in covered:
            info = scene_narrations[si]
            narr = " ".join(info["narrations"])
            marker = "[NEW]" if si > prev_checkpoint else "[ALREADY QUIZZED]"
            coverage_text.append(f"  {marker} Scene {si} ({info['title']}): {narr}")

        focus_note = ""
        if prev_checkpoint >= 0:
            focus_note = (
                f"\n  IMPORTANT: Focus questions on NEW material from scenes "
                f"{prev_checkpoint + 1}-{idx}. Scenes 0-{prev_checkpoint} were already quizzed."
            )

        checkpoint_parts.append(
            f"CHECKPOINT at scene {idx} — cumulative, covers scenes 0-{idx}:{focus_note}\n"
            + "\n".join(coverage_text)
        )
        prev_checkpoint = idx

    checkpoints_text = "\n\n".join(checkpoint_parts)
    expected_dist = DIFFICULTY_DISTRIBUTIONS.get(difficulty, DIFFICULTY_DISTRIBUTIONS["beginner"])
    dist_desc = ", ".join(f"Q{i+1}: {d}" for i, d in enumerate(expected_dist))

    scene_indices_str = ", ".join(str(i) for i in indices)
    prompt = (
        f"TOPIC: {lesson_data.get('title', 'Unknown')}\n"
        f"DIFFICULTY LEVEL: {difficulty}\n"
        f"DIFFICULTY DISTRIBUTION per checkpoint (3 questions each): {dist_desc}\n"
        f"NUMBER OF CHECKPOINTS: {len(indices)}\n"
        f"CHECKPOINT SCENE INDICES: {scene_indices_str}\n\n"
        f"LESSON CONTENT BY CHECKPOINT:\n{checkpoints_text}\n\n"
        f"Generate quiz questions for EXACTLY these {len(indices)} checkpoints. "
        f"Use the 'scene' field values: {scene_indices_str}. "
        f"Each quiz covers ALL material from scene 0 through its checkpoint scene."
    )

    logger.info("[QUIZ] Starting quiz generation for checkpoints %s...", indices)
    t3 = time.time()
    quiz_text = ""
    event_count = 0
    gemini_quiz_error = None
    quiz_usage = None
    fallback_quiz_usage = None
    if _GROQ_FIRST:
        # LLM_PRIMARY=groq: Groq first, Gemini only if Groq fails or answers
        # something that is not a complete quiz.
        groq_partial: tuple[str, object] | None = None
        try:
            quiz_text, fallback_quiz_usage = await generate_quizzes_fallback(
                prompt=prompt, quiz_system_prompt=QUIZ_GENERATION_PROMPT, rungs="openai",
                max_rate_wait=_GROQ_MAX_RATE_WAIT,
            )
            if not _is_json_object(quiz_text):
                logger.warning("[QUIZ] Groq answer is not a JSON object — trying Gemini")
                quiz_text, fallback_quiz_usage = "", None
            elif not _quiz_complete(quiz_text, scene_count, difficulty, indices):
                # A short quiz (one question for a checkpoint of three) used to be
                # accepted, its checkpoint dropped, and the lesson then went
                # uncached for having no quiz: the next learner paid for it again.
                logger.warning("[QUIZ] Groq answer is missing checkpoints or questions — trying Gemini")
                groq_partial = (quiz_text, fallback_quiz_usage)
                quiz_text, fallback_quiz_usage = "", None
        except Exception as e:
            logger.warning("[QUIZ] Groq quiz failed: %s — trying Gemini", e)
        if not quiz_text.strip():
            gemini_quiz_error = RuntimeError("groq quiz rung failed")
            try:
                quiz_text, quiz_usage, event_count = await _drive_gemini(
                    _quiz_runners,
                    user_id="system",
                    content=types.Content(parts=[types.Part(text=prompt)]),
                )
            except Exception as e:
                if groq_partial is not None:
                    # Gemini is out: Groq's incomplete quiz still has good checkpoints.
                    logger.warning("[QUIZ] Gemini quiz failed (%s) — keeping Groq's incomplete quiz", e)
                    quiz_text, fallback_quiz_usage = groq_partial
                else:
                    # Gemini is out too: back to Groq, this time waiting out its window.
                    logger.warning("[QUIZ] Gemini quiz failed (%s) — retrying Groq without a wait cap", e)
                    quiz_text, fallback_quiz_usage = await generate_quizzes_fallback(
                        prompt=prompt, quiz_system_prompt=QUIZ_GENERATION_PROMPT, rungs="openai",
                    )
            if not quiz_text.strip() and groq_partial is not None:
                quiz_text, fallback_quiz_usage = groq_partial
    else:
        try:
            quiz_text, quiz_usage, event_count = await _drive_gemini(
                _quiz_runners,
                user_id="system",
                content=types.Content(parts=[types.Part(text=prompt)]),
            )
        except Exception as e:
            gemini_quiz_error = e
            logger.warning("[QUIZ] Gemini quiz runner failed (all keys): %s — trying OpenAI-compatible fallback", e)

    if not _GROQ_FIRST and (not quiz_text.strip() or gemini_quiz_error):
        quiz_text, fallback_quiz_usage = await generate_quizzes_fallback(
            prompt=prompt, quiz_system_prompt=QUIZ_GENERATION_PROMPT,
            model=claude_model,
        )

    quiz_ms = (time.time() - t3) * 1000
    quiz_usage_dict, quiz_model, quiz_token_log = _summarize_usage(quiz_usage, fallback_quiz_usage)
    logger.info("[QUIZ] Done in %.1fs — %d events, %d chars%s", quiz_ms / 1000, event_count, len(quiz_text), quiz_token_log)
    await record_agent_run(
        request_id, "quiz_generator", topic or lesson_data.get("title", ""), language,
        quiz_usage_dict, quiz_ms, used_fallback=bool(gemini_quiz_error),
        model=quiz_model or GEMINI_QUIZ_MODEL,
    )

    quiz_text = strip_fences(quiz_text)
    try:
        quiz_data = json.loads(quiz_text)
    except json.JSONDecodeError as e:
        trace_agent_call(
            trace, agent_name="quiz_generator", input_text=prompt[:500],
            output_text=quiz_text[:2000], latency_ms=quiz_ms, error=f"JSON parse error: {e}",
            usage=quiz_usage_dict,
        )
        raise ValueError(f"Failed to parse quiz JSON: {e}")

    quizzes = validate_quizzes(quiz_data, scene_count, difficulty, expected_scenes=indices)

    trace_agent_call(
        trace, agent_name="quiz_generator", input_text=prompt[:500],
        output_text=quiz_text[:5000], latency_ms=quiz_ms,
        metadata={"scene_count": scene_count, "quiz_count": len(quizzes), "checkpoint_indices": indices},
        usage=quiz_usage_dict,
    )

    return quizzes
