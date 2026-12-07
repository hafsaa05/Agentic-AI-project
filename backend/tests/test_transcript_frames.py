"""Caption frames forwarded from a Gemini Live event.

This exists for a silent failure. The websocket loop only ever looked at
`event.content.parts`, but ADK 2.x delivers transcription on a dedicated event
whose `content` is None — so the `if not event.content: continue` guard skipped
every one of them and the live caption never received a single word. The board
fell back to the scripted narration and nothing in the logs said why.

The `at` stamp is the second half: it is how much narration audio had already
been streamed when the delta appeared, which is what lets the client light up
captions on the word being spoken instead of on the generation stream, which
runs well ahead of playback.
"""

from types import SimpleNamespace

from backend.main import transcript_frames


def _event(*, partial=True, output=None, input_=None, content="unset"):
    """An ADK-shaped event. Transcription events carry no content at all."""
    return SimpleNamespace(
        partial=partial,
        output_transcription=SimpleNamespace(text=output) if output is not None else None,
        input_transcription=SimpleNamespace(text=input_) if input_ is not None else None,
        content=None if content == "unset" else content,
    )


def test_model_delta_is_forwarded_with_its_audio_position():
    frames = transcript_frames(_event(output="Bahut se log "), 12.5)
    assert frames == [{
        "type": "transcript",
        "role": "model",
        "text": "Bahut se log ",
        "at": 12.5,
    }]


def test_finished_frame_is_dropped():
    """ADK re-sends the whole turn with partial=False; forwarding it would
    duplicate every caption in the step."""
    assert transcript_frames(_event(partial=False, output="the entire turn again"), 30.0) == []


def test_user_speech_is_forwarded_without_a_stamp():
    """The mic bubble is not karaoke — it has no narration audio to ride."""
    frames = transcript_frames(_event(input_="sir ek sawal hai"), 8.0)
    assert frames == [{"type": "transcript", "role": "user", "text": "sir ek sawal hai"}]


def test_both_transcriptions_on_one_event_keep_model_first():
    frames = transcript_frames(_event(output="jee farmaiye", input_="sir"), 3.0)
    assert [f["role"] for f in frames] == ["model", "user"]


def test_events_with_nothing_to_say_produce_nothing():
    assert transcript_frames(_event(), 0.0) == []
    assert transcript_frames(_event(output=""), 0.0) == []
    assert transcript_frames(SimpleNamespace(), 0.0) == []


def test_audio_only_event_produces_nothing():
    """Audio rides content parts and is handled separately; it must not be
    mistaken for a caption."""
    audio = SimpleNamespace(
        partial=False,
        content=SimpleNamespace(parts=[SimpleNamespace(inline_data=b"...", text=None)]),
        output_transcription=None,
        input_transcription=None,
    )
    assert transcript_frames(audio, 5.0) == []


def test_stamp_starts_at_zero_before_any_audio_has_streamed():
    frames = transcript_frames(_event(output="Assalam-o-alaikum"), 0.0)
    assert frames[0]["at"] == 0.0
