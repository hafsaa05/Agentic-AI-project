"""Narration speech synthesis via Gemini TTS.

The Live API narration agent (backend/voice_agent.py) re-speaks a script the
lesson agent has already written, live, on every single play — including replays
of a lesson that has not changed. Native audio output is the most expensive token
class in the pipeline, so that is the largest recurring cost in the product and
it is paid over and over for identical words.

This module synthesizes narration once so it can be stored and replayed for free
(see backend/narration_store.py). The Live session stays for what it is actually
needed for: answering the learner's questions.

Gemini TTS returns RAW PCM — signed 16-bit, mono, 24 kHz, with no container.
A browser <audio> element cannot play that, so it is wrapped in a WAV header
here rather than in the request handler; shipping headerless PCM to the client
is a silent-playback bug that looks like a network failure.
"""

import asyncio
import io
import logging
import time
import wave

from google.genai import types

from backend.config import (
    GEMINI_API_KEYS,
    GEMINI_KEY_COOLDOWN_SECONDS,
    GEMINI_TTS_MODEL,
    TTS_VOICE,
)
from backend.gemini_client import get_client
from backend.token_costs import usage_from_metadata

logger = logging.getLogger(__name__)

# Format Gemini TTS emits. Fixed by the API, not a preference.
PCM_SAMPLE_RATE = 24_000
PCM_CHANNELS = 1
PCM_SAMPLE_WIDTH = 2  # bytes (16-bit signed)

WAV_MIME = "audio/wav"

# Guard against a pathological narration blowing up a single request. Steps are
# 1-4 sentences by prompt design; anything far past that is a malformed lesson.
MAX_NARRATION_CHARS = 2_000


# key -> time before which it is not tried first. The TTS free tier is a small
# DAILY quota per key; without this, once key 1 runs out every line of every
# lesson pays a failed call on it before reaching key 2 (seen live: 4 of 4 lines).
# A cooling key moves to the back, never out: a re-probe still beats no audio.
_key_cooldowns: dict[str | None, float] = {}
_QUOTA_MARKERS = ("429", "RESOURCE_EXHAUSTED", "quota", "Quota")


def _ordered_keys(keys: list[str | None], now: float) -> list[str | None]:
    ready = [k for k in keys if _key_cooldowns.get(k, 0.0) <= now]
    return ready + [k for k in keys if k not in ready]


def _note_quota(key: str | None, err: Exception) -> None:
    if GEMINI_KEY_COOLDOWN_SECONDS > 0 and any(m in str(err) for m in _QUOTA_MARKERS):
        _key_cooldowns[key] = time.time() + GEMINI_KEY_COOLDOWN_SECONDS


def pcm_to_wav(pcm: bytes) -> bytes:
    """Wrap raw PCM in a WAV container so browsers can play it directly."""
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(PCM_CHANNELS)
        wf.setsampwidth(PCM_SAMPLE_WIDTH)
        wf.setframerate(PCM_SAMPLE_RATE)
        wf.writeframes(pcm)
    return buf.getvalue()


def _extract_pcm(response) -> bytes | None:
    """Pull inline audio bytes out of a generate_content response.

    Returns None when the model answered with text instead of audio — a known
    occasional TTS failure mode, and the reason the caller retries on the next
    key rather than treating the response as success.
    """
    for candidate in getattr(response, "candidates", None) or []:
        content = getattr(candidate, "content", None)
        for part in getattr(content, "parts", None) or []:
            inline = getattr(part, "inline_data", None)
            data = getattr(inline, "data", None)
            if data:
                return data
    return None


def _speech_config(voice: str) -> types.GenerateContentConfig:
    return types.GenerateContentConfig(
        response_modalities=["AUDIO"],
        speech_config=types.SpeechConfig(
            voice_config=types.VoiceConfig(
                prebuilt_voice_config=types.PrebuiltVoiceConfig(voice_name=voice)
            )
        ),
    )


def build_prompt(text: str, language: str) -> str:
    """Style directive + the line to speak.

    Gemini TTS is prompt-steerable, so the tutor's delivery is described here
    rather than left to the default reading voice — a flat narration is the most
    common complaint about synthesized lessons.
    """
    style = (
        "Read the following aloud as a warm, encouraging teacher speaking to one "
        "student at a chalkboard. Natural pace, clear diction, gentle emphasis on "
        "the key idea. Do not add, omit or announce anything — speak only the text."
    )
    if (language or "").strip().lower() == "urdu":
        style += " Speak in Urdu with natural Urdu pronunciation."
    return f"{style}\n\n{text}"


async def synthesize(
    text: str, *, voice: str | None = None, language: str = "english"
) -> tuple[bytes | None, dict | None]:
    """Synthesize one narration line to WAV bytes. Returns (None, None) if every key fails.

    Keys are tried in order, matching the lesson agent's rotation: a quota error
    on the first key must not take narration down when other keys are configured.

    The usage dict alongside the audio is what lets the caller record this call's
    real cost — native audio output is the most expensive token class in the
    pipeline (see module docstring), so silently discarding it here would leave
    that cost invisible everywhere downstream.
    """
    clean = (text or "").strip()
    if not clean:
        return None, None
    if len(clean) > MAX_NARRATION_CHARS:
        logger.warning("Narration is %d chars — truncating to %d for TTS", len(clean), MAX_NARRATION_CHARS)
        clean = clean[:MAX_NARRATION_CHARS]

    selected_voice = voice or TTS_VOICE
    config = _speech_config(selected_voice)
    prompt = build_prompt(clean, language)
    keys: list[str | None] = _ordered_keys(list(GEMINI_API_KEYS) or [None], time.time())

    for idx, key in enumerate(keys):
        try:
            response = await get_client(key).aio.models.generate_content(
                model=GEMINI_TTS_MODEL, contents=prompt, config=config
            )
        except Exception as e:
            _note_quota(key, e)
            logger.warning(
                "[TTS] key #%d/%d failed: %s%s",
                idx + 1, len(keys), e, " — trying next key" if idx + 1 < len(keys) else " — no keys left",
            )
            continue

        pcm = _extract_pcm(response)
        if pcm:
            usage = usage_from_metadata(getattr(response, "usage_metadata", None))
            return pcm_to_wav(pcm), usage
        # The model answered in text instead of audio. Rare, and retrying is the
        # documented remedy, so fall through to the next key rather than caching
        # a failure.
        logger.warning("[TTS] key #%d/%d returned no audio part — retrying", idx + 1, len(keys))

    logger.error("[TTS] Synthesis failed for %d chars after %d key(s)", len(clean), len(keys))
    return None, None


async def synthesize_many(
    texts: list[str], *, voice: str | None = None, language: str = "english", concurrency: int = 3
) -> list[tuple[bytes | None, dict | None]]:
    """Synthesize several narrations concurrently, preserving order.

    Concurrency is capped because the free tier rate-limits hard and a whole
    lesson's steps fired at once reliably trips it — which would cost the entire
    batch, not just the excess.
    """
    semaphore = asyncio.Semaphore(max(1, concurrency))

    async def one(text: str) -> tuple[bytes | None, dict | None]:
        async with semaphore:
            return await synthesize(text, voice=voice, language=language)

    return await asyncio.gather(*(one(t) for t in texts))
