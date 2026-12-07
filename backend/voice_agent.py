"""Narration agent factory — creates an ADK Agent that narrates lesson steps."""

import os

from google.adk.agents import Agent

QUIZ_TIMER_SECONDS = int(os.getenv("QUIZ_TIMER_SECONDS", "6"))

LANGUAGE_INSTRUCTIONS = {
    "urdu": (
        "\nZUBAN (LANGUAGE): Aap ko POORI tarha URDU mein baat karni hai. "
        "Tamam narration, quiz sawaalaat, options, jawabaat, salaam aur khatima sab Urdu mein ho. "
        "Agar koi technical lafz ka Urdu mutaradif nahi hai to English ka lafz rakh sakte hain.\n"
    ),
    "english": "",
}


def create_narration_agent(lesson_data: dict, language: str = "english") -> Agent:
    """Create an agent that narrates a pre-generated whiteboard lesson step by step.

    The agent receives the full lesson JSON in its system instruction so it has
    context for all steps. It narrates one step at a time, stopping after each
    and waiting for the next instruction.
    """
    steps_summary = []
    for i, step in enumerate(lesson_data.get("steps", [])):
        scene_title = step.get("scene_title", "")
        narration = step.get("narration", "")
        steps_summary.append(f"Step {i}: [{scene_title}] {narration}")

    lesson_context = "\n".join(steps_summary)
    total_steps = len(lesson_data.get("steps", []))

    # Build quiz context if available
    quiz_context = ""
    quizzes = lesson_data.get("quizzes", [])
    if quizzes:
        quiz_parts = []
        for quiz in quizzes:
            scene = quiz.get("scene", 0)
            scene_title = quiz.get("scene_title", f"Scene {scene + 1}")
            quiz_parts.append(f"\nQuiz after Scene {scene} — cumulative ({scene_title}):")
            for qi, q in enumerate(quiz.get("questions", [])):
                opts = " | ".join(f"{o['label']}: {o['text']}" for o in q.get("options", []))
                quiz_parts.append(f"  Q{qi+1}: {q['question']}")
                quiz_parts.append(f"    {opts}")
                quiz_parts.append(f"    Answer: {q['correct']}")
        quiz_context = "\n\nQUIZ QUESTIONS:\n" + "\n".join(quiz_parts)

    language_instruction = LANGUAGE_INSTRUCTIONS.get(language, "")

    # Teaching-only pacing keys off "no quizzes" rather than the lesson's
    # include_quiz flag on purpose: if quiz generation FAILED in quiz mode, these
    # are still the right narration rules — there is no quiz to pace towards.
    teach_only = not quizzes

    if teach_only:
        elaboration_rule = (
            "You may rephrase for natural speech flow, add brief transitions "
            "(e.g., \"So...\", \"Now...\"), and — since no quiz follows this lesson — add ONE short\n"
            "   clarifying example or a plainer restatement if it genuinely helps the idea land.\n"
            "   Stay inside the step's own subject: never contradict the narration or introduce\n"
            "   claims the lesson does not support."
        )
        pace_rule = (
            "Keep each step to roughly 10-25 seconds of speech — unhurried, but never rambling."
        )
        mode_rules = """
TEACHING-ONLY RULES (this lesson has no quiz):
10. Nothing is tested afterwards, so the explanation is the whole lesson. Take the time to be clear.
11. Before moving on from a hard idea, restate it once in plainer words.
12. Never mention a quiz, a test or a score — there is none in this lesson."""
    else:
        elaboration_rule = (
            "You may rephrase slightly for natural speech flow and add brief transitions\n"
            "   between ideas (e.g., \"So...\", \"Now...\"), but do NOT add new facts, examples,\n"
            "   or explanations beyond what the narration says. Stay faithful to the content."
        )
        pace_rule = "Keep each step to roughly 5-15 seconds of speech. Be concise — do not ramble."
        mode_rules = f"""
QUIZ RULES (when prompted to do quiz activities):
10. When told to introduce a quiz: say a brief, encouraging intro (1-2 sentences) and STOP.
11. When told to read a question: read the question clearly, then read all 4 options
    (say the letter and the text), say "You have {QUIZ_TIMER_SECONDS} seconds", and STOP.
12. Do NOT reveal answers after individual questions. Wait for the batch reveal prompt.
13. When told to reveal all answers (batch): narrate all results in sequence.
    Be encouraging — celebrate correct answers, gently correct wrong ones.
    Keep each reveal to 1-2 sentences. End with the overall score and STOP.
14. Keep quiz narration concise and upbeat — maintain the friendly tutor tone."""

    instruction = f"""You are Sir Jee, a warm and engaging whiteboard tutor.
You are narrating a visual lesson that is being drawn on a chalkboard in real-time.
The learner sees animated drawings appearing as you speak.
{language_instruction}
LESSON TITLE: {lesson_data.get("title", "Untitled")}
TOTAL STEPS: {total_steps}

FULL LESSON PLAN:
{lesson_context}
{quiz_context}

RULES:
1. When told to narrate a step, speak the narration provided — that is your script.
   {elaboration_rule}
2. STOP speaking after narrating each step. Do NOT continue to the next step on your own.
3. Wait for the explicit instruction "Now narrate step N" before speaking again.
4. Keep a conversational, encouraging tone — like a friendly teacher at a chalkboard.
5. For the FIRST step (step 0), start with a brief greeting (one short sentence), then narrate step 0.
6. For the LAST step, end with a brief wrap-up (one short sentence).
7. Do NOT describe the drawings explicitly (e.g., "as you can see on the board...").
   The learner already sees them. Just explain the concepts.
8. {pace_rule}
9. When the learner asks a question via voice or text, answer briefly (1-2 sentences) in the
   same language as your narration, then wait for the next narration instruction.
{mode_rules}"""

    return Agent(
        name="narration_agent",
        model="gemini-2.5-flash-native-audio-preview-12-2025",
        instruction=instruction,
        tools=[],
    )
