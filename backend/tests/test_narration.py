"""Unit tests for narration synthesis, WAV wrapping and the audio cache key."""

import io
import wave
from types import SimpleNamespace

import pytest

from backend import tts
from backend.narration_store import audio_key
from backend.tts import (
    MAX_NARRATION_CHARS,
    PCM_CHANNELS,
    PCM_SAMPLE_RATE,
    PCM_SAMPLE_WIDTH,
    _extract_pcm,
    build_prompt,
    pcm_to_wav,
    synthesize,
    synthesize_many,
)

PCM = b"\x01\x02" * 240  # 240 frames of 16-bit mono


def _response(data: bytes | None, *, text: str | None = None):
    """Shape a fake generate_content response with (or without) an audio part."""
    part = SimpleNamespace(inline_data=SimpleNamespace(data=data) if data else None, text=text)
    return SimpleNamespace(candidates=[SimpleNamespace(content=SimpleNamespace(parts=[part]))])


# ── WAV wrapping ──────────────────────────────────────────────────

def test_pcm_is_wrapped_in_a_playable_wav_container():
    """Gemini returns headerless PCM. Serving that to an <audio> element is a
    silent-playback bug that looks like a network failure."""
    data = pcm_to_wav(PCM)

    assert data[:4] == b"RIFF" and data[8:12] == b"WAVE"
    with wave.open(io.BytesIO(data), "rb") as wf:
        assert wf.getnchannels() == PCM_CHANNELS
        assert wf.getframerate() == PCM_SAMPLE_RATE
        assert wf.getsampwidth() == PCM_SAMPLE_WIDTH
        assert wf.readframes(wf.getnframes()) == PCM


def test_wav_wrapping_preserves_every_byte():
    assert pcm_to_wav(PCM)[-len(PCM):] == PCM


# ── response parsing ──────────────────────────────────────────────

def test_audio_part_is_extracted():
    assert _extract_pcm(_response(PCM)) == PCM


def test_text_only_response_yields_no_audio():
    """A known occasional TTS failure mode is answering in text. It must read as
    a failure so the caller retries, not as an empty success that gets cached."""
    assert _extract_pcm(_response(None, text="Have a wonderful day!")) is None


@pytest.mark.parametrize("bad", [SimpleNamespace(candidates=None), SimpleNamespace(candidates=[])])
def test_malformed_responses_do_not_raise(bad):
    assert _extract_pcm(bad) is None


# ── prompt ────────────────────────────────────────────────────────

def test_prompt_carries_the_text_and_a_delivery_style():
    prompt = build_prompt("Water evaporates from the ocean.", "english")
    assert "Water evaporates from the ocean." in prompt
    assert "teacher" in prompt.lower()


def test_urdu_adds_a_pronunciation_directive():
    assert "Urdu" in build_prompt("Salaam", "urdu")
    assert "Urdu" not in build_prompt("Hello", "english")


# ── synthesize ────────────────────────────────────────────────────

class _FakeClient:
    """Stands in for a genai Client; scripts one outcome per API key."""

    def __init__(self, outcomes):
        self._outcomes = outcomes
        self.calls = 0
        self.aio = SimpleNamespace(models=SimpleNamespace(generate_content=self._generate))

    async def _generate(self, **kwargs):
        outcome = self._outcomes[min(self.calls, len(self._outcomes) - 1)]
        self.calls += 1
        if isinstance(outcome, Exception):
            raise outcome
        return outcome


@pytest.fixture
def two_keys(monkeypatch):
    monkeypatch.setattr(tts, "GEMINI_API_KEYS", ["key-a", "key-b"])
    monkeypatch.setattr(tts, "_key_cooldowns", {})


def _patch_client(monkeypatch, client):
    monkeypatch.setattr(tts, "get_client", lambda _key: client)
    return client


@pytest.mark.asyncio
async def test_successful_synthesis_returns_wav(monkeypatch, two_keys):
    client = _patch_client(monkeypatch, _FakeClient([_response(PCM)]))
    audio, usage = await synthesize("The sun heats the ocean.")

    assert audio is not None and audio[:4] == b"RIFF"
    assert usage is None, "the fake response carries no usage_metadata"
    assert client.calls == 1, "a working first key must not try the others"


@pytest.mark.asyncio
async def test_successful_synthesis_reports_usage(monkeypatch, two_keys):
    """The whole point of returning usage: without it the admin dashboard has no
    way to price the most expensive token class in the pipeline (native audio)."""
    response = _response(PCM)
    response.usage_metadata = SimpleNamespace(
        prompt_token_count=12, candidates_token_count=340, total_token_count=352, cached_content_token_count=0,
    )
    _patch_client(monkeypatch, _FakeClient([response]))
    _audio, usage = await synthesize("The sun heats the ocean.")

    assert usage == {"input": 12, "output": 340, "total": 352, "cached": 0}


@pytest.mark.asyncio
async def test_a_failing_key_rotates_to_the_next(monkeypatch, two_keys):
    """A quota error on one key must not take narration down when others exist."""
    client = _patch_client(monkeypatch, _FakeClient([RuntimeError("429 quota"), _response(PCM)]))
    audio, _usage = await synthesize("Hello.")

    assert audio is not None
    assert client.calls == 2


@pytest.mark.asyncio
async def test_a_key_out_of_quota_is_tried_last_on_the_next_line(monkeypatch, two_keys):
    """Seen live: key 1's daily TTS quota ran out and every later line paid a
    failed call on it first. After one quota error it goes to the back."""
    asked: list[str] = []

    def client_for(key):
        asked.append(key)
        outcome = RuntimeError("429 RESOURCE_EXHAUSTED") if key == "key-a" else _response(PCM)
        return _FakeClient([outcome])

    monkeypatch.setattr(tts, "get_client", client_for)
    assert (await synthesize("Line one."))[0] is not None
    assert (await synthesize("Line two."))[0] is not None
    assert asked == ["key-a", "key-b", "key-b"]


@pytest.mark.asyncio
async def test_a_non_quota_failure_does_not_bench_the_key(monkeypatch, two_keys):
    _patch_client(monkeypatch, _FakeClient([RuntimeError("connection reset"), _response(PCM)]))
    await synthesize("Hello.")
    assert tts._key_cooldowns == {}


@pytest.mark.asyncio
async def test_text_only_answer_retries_on_the_next_key(monkeypatch, two_keys):
    client = _patch_client(monkeypatch, _FakeClient([_response(None, text="oops"), _response(PCM)]))
    audio, _usage = await synthesize("Hello.")
    assert audio is not None
    assert client.calls == 2


@pytest.mark.asyncio
async def test_all_keys_failing_returns_none(monkeypatch, two_keys):
    """(None, None) is what makes the endpoint answer 503 so the board can fall
    back to the Live agent instead of playing silence."""
    _patch_client(monkeypatch, _FakeClient([RuntimeError("down"), RuntimeError("down")]))
    assert await synthesize("Hello.") == (None, None)


@pytest.mark.asyncio
@pytest.mark.parametrize("empty", ["", "   ", None])
async def test_empty_narration_never_calls_the_model(monkeypatch, two_keys, empty):
    client = _patch_client(monkeypatch, _FakeClient([_response(PCM)]))
    assert await synthesize(empty) == (None, None)
    assert client.calls == 0


@pytest.mark.asyncio
async def test_overlong_narration_is_truncated_not_rejected(monkeypatch, two_keys):
    captured = {}

    class Recording(_FakeClient):
        async def _generate(self, **kwargs):
            captured["contents"] = kwargs["contents"]
            return await super()._generate(**kwargs)

    _patch_client(monkeypatch, Recording([_response(PCM)]))
    audio, _usage = await synthesize("x" * (MAX_NARRATION_CHARS + 500))
    assert audio is not None
    # Assert on the trailing run rather than a total count — the style directive
    # prepended to every prompt contains an "x" of its own (in "text").
    sent = captured["contents"]
    assert sent.endswith("x" * MAX_NARRATION_CHARS)
    assert not sent.endswith("x" * (MAX_NARRATION_CHARS + 1))


@pytest.mark.asyncio
async def test_synthesize_many_preserves_order_and_reports_failures(monkeypatch, two_keys):
    async def fake(text, *, voice=None, language="english"):
        return (None, None) if text == "bad" else (f"wav:{text}".encode(), None)

    monkeypatch.setattr(tts, "synthesize", fake)
    assert await synthesize_many(["a", "bad", "c"]) == [
        (b"wav:a", None), (None, None), (b"wav:c", None),
    ]


# ── content-addressed audio key ───────────────────────────────────

def test_same_line_same_settings_is_one_clip():
    a = audio_key("Water evaporates.", "Kore", "tts-1", "english")
    b = audio_key("  Water   evaporates.  ", "Kore", "tts-1", "english")
    assert a == b, "cosmetic whitespace must not orphan stored audio"


def test_case_is_significant_because_it_drives_pronunciation():
    assert audio_key("lead", "Kore", "tts-1", "english") != audio_key("LEAD", "Kore", "tts-1", "english")


@pytest.mark.parametrize(
    "args",
    [
        ("Other text.", "Kore", "tts-1", "english"),
        ("Water evaporates.", "Puck", "tts-1", "english"),
        ("Water evaporates.", "Kore", "tts-2", "english"),
        ("Water evaporates.", "Kore", "tts-1", "urdu"),
    ],
)
def test_changing_text_voice_model_or_language_changes_the_key(args):
    """Changing the voice or model must never serve audio in the old voice."""
    base = audio_key("Water evaporates.", "Kore", "tts-1", "english")
    assert audio_key(*args) != base
