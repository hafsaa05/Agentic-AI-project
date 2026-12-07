"""Input sanitization: HTML stripping, profanity filtering, injection detection."""

import re

from better_profanity import profanity
from fastapi import HTTPException

from backend.security.blocklist import check_injection, check_sensitive_topic

# better_profanity's list includes clinical anatomy and reproduction terms, so a
# biology question like "difference between vagina and vulva" was rejected as
# profanity. These words are textbook vocabulary; slang and explicit terms stay
# blocked.
EDUCATIONAL_WHITELIST: tuple[str, ...] = (
    # Reproductive anatomy
    "vagina", "vulva", "labia", "clitoris", "hymen", "uterus", "womb", "ovary",
    "penis", "foreskin", "testicle", "testes", "scrotum", "gonad", "gonads",
    "breasts", "nipple", "nipples", "pubic",
    # Reproduction and physiology
    "sex", "sexual", "sperm", "semen", "ejaculation", "erection",
    "menstruation", "anus", "rectum", "urine",
    # Ordinary words with non-offensive senses
    "naked",  # "naked eye"
    "virgin",  # "virgin olive oil", "virgin forest"
    "kill",  # "white blood cells kill bacteria"
    "stroke",  # "four stroke engine", "heat stroke", "piston stroke"
)

# Initialize profanity filter once
profanity.load_censor_words(whitelist_words=list(EDUCATIONAL_WHITELIST))


def sanitize_input(text: str) -> str:
    """Sanitize user input text. Raises HTTPException(400) on violation."""
    # Reject any input containing HTML/script tags outright
    if re.search(r"<[^>]+>", text):
        raise HTTPException(
            status_code=400,
            detail="HTML and script tags are not allowed.",
        )

    # Remove control characters (keep newlines and tabs)
    text = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]", "", text)

    text = text.strip()

    if not text:
        raise HTTPException(status_code=400, detail="Input cannot be empty.")

    # Profanity check
    if profanity.contains_profanity(text):
        raise HTTPException(
            status_code=400,
            detail="Please keep your input appropriate for an educational setting.",
        )

    # Prompt injection check
    if check_injection(text):
        raise HTTPException(
            status_code=400,
            detail="Your input contains disallowed patterns. Please rephrase your request.",
        )

    # Sensitive / dangerous topic check
    if check_sensitive_topic(text):
        raise HTTPException(
            status_code=400,
            detail="This topic isn't suitable for an educational lesson. Please choose a different topic.",
        )

    return text
