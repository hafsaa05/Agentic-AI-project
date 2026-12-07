"""Share style notes between the lesson generator and the MCP prompts.

Changing a guideline string changes LESSON_FINGERPRINT and so invalidates the
lesson cache.
"""

from __future__ import annotations

import re


AGE_GROUP_GUIDELINES = {
    "1-5": "very simple, concrete, playful language, everyday analogies, short sentences",
    "6-10": "simple concepts, relatable examples, curiosity-driven, fun tone",
    "10-18": "scientific terminology, processes, real-world applications, engaging",
    "18-25": "MDCAT/ECAT exam aspirants; rigorous but relatable, exam-relevant framing, memory hooks and mnemonics, confident encouraging tone",
    "18-40": "full complexity, technical depth, professional tone",
    "40-60": "clear explanations, practical applications, balanced depth",
    "60+": "patient pacing, clear language, relatable context, no jargon",
}

DIFFICULTY_GUIDELINES = {
    "beginner": "foundational concepts, minimal prerequisites, define all terms",
    "intermediate": "build on basics, introduce nuance, some technical vocabulary",
    "advanced": "deep analysis, edge cases, expert-level detail, assume prior knowledge",
}

AGE_GROUPS: tuple[str, ...] = tuple(AGE_GROUP_GUIDELINES)
LEVELS: tuple[str, ...] = tuple(DIFFICULTY_GUIDELINES)


def age_group_for(age: str | int) -> str:
    """Resolve an explicit age band or a whole number of years."""
    message = (
        "age must be a number of years (1-120) or one of "
        "1-5, 6-10, 10-18, 18-25, 18-40, 40-60, 60+"
    )
    if isinstance(age, str):
        age = age.strip()
        band = re.sub(r"\s+", "", age).replace("–", "-").replace("—", "-")
        if band in AGE_GROUP_GUIDELINES:
            return band
        match = re.fullmatch(r"(?:age\s+)?([0-9]+)(?:\s+years)?", age, re.IGNORECASE)
        if match is None:
            raise ValueError(message)
        try:
            age = int(match.group(1))
        except ValueError:
            raise ValueError(message) from None
    if not isinstance(age, int) or isinstance(age, bool) or not 1 <= age <= 120:
        raise ValueError(message)
    for upper, band in (
        (5, "1-5"), (9, "6-10"), (17, "10-18"), (25, "18-25"),
        (40, "18-40"), (60, "40-60"), (120, "60+"),
    ):
        if age <= upper:
            return band
    raise ValueError(message)


def level_for(level: str | None) -> str:
    """Default to beginner and normalize a supported difficulty level."""
    level = level.strip().lower() if level is not None else ""
    if not level:
        return "beginner"
    if level not in DIFFICULTY_GUIDELINES:
        raise ValueError("level must be beginner, intermediate or advanced")
    return level
