"""Generate the promo voiceover with the app's own tutor voice (Gemini TTS, "Kore").

Same model, voice and keys as backend/tts.py, so the promo sounds like the product.
One WAV per line, written to assets/audio/vo/<id>.wav; existing files are skipped
so a re-run only pays for lines that changed (delete a file to regenerate it).

Usage: python make_voice.py <repo-root-.env> <out-dir>
"""

import os
import sys
import time
import wave
from pathlib import Path

from dotenv import load_dotenv
from google import genai
from google.genai import types

MODEL = os.getenv("GEMINI_TTS_MODEL", "gemini-2.5-flash-preview-tts")
VOICE = "Kore"

TEACH = (
    "Read the following aloud as a warm, encouraging teacher speaking to one student "
    "at a smart board, drawing as she explains. Natural pace, clear diction, gentle "
    "emphasis on the key idea. Do not add, omit or announce anything — speak only the text."
)
TEACH_UR = (
    "Read the following aloud in Urdu, with natural Pakistani Urdu pronunciation, as a warm, "
    "encouraging teacher speaking to one student at a smart board, drawing as she explains. "
    "Natural pace, clear diction. Do not add, omit or announce anything — speak only the text."
)
PROMO = (
    "Read the following aloud as the same warm teacher, now presenting her product with "
    "confident, upbeat energy — like a polished launch video. Crisp and lively, not rushed. "
    "Do not add, omit or announce anything — speak only the text."
)

LINES = [
    # the heart lesson is taught in Urdu, like the app; captions show Roman Urdu
    ("u01", TEACH_UR, "آئیے دیکھتے ہیں، آپ کا دل خون کیسے پمپ کرتا ہے۔"),
    ("u02", TEACH_UR, "اصل میں یہ دو پمپ ہیں، جو ساتھ ساتھ کام کرتے ہیں۔"),
    ("u03", TEACH_UR, "دایاں حصہ استعمال شدہ، نیلا خون پھیپھڑوں تک بھیجتا ہے۔"),
    ("u04", TEACH_UR, "اور بایاں حصہ تازہ، لال خون پورے جسم میں پمپ کرتا ہے۔"),
    ("l01", TEACH, "Let's see how your heart pumps blood."),
    ("l02", TEACH, "It's really two pumps, working side by side."),
    ("l03", TEACH, "The right side sends used, blue blood to the lungs."),
    ("l04", TEACH, "The left side pumps fresh, red blood out to your whole body."),
    ("l05", TEACH, "Lub... dub. That's the valves snapping shut."),
    ("l06", PROMO, "No human drew that. Your AI tutor did — live."),
    ("l07", PROMO, "Meet Sir Jee — your AI tutor for MDCAT and ECAT."),
    ("l08", PROMO, "Tutors cost a fortune. Academies won't wait. And chatbots? Just walls of text."),
    ("l09", PROMO, "Just type any topic — and watch it come alive."),
    ("l10a", PROMO, "Physics."),
    ("l10b", PROMO, "Engines."),
    ("l10c", PROMO, "Atoms. Every concept, drawn step by step."),
    ("l11", PROMO, "Ask questions any time, take quizzes, and earn your certificate — in Urdu or English."),
    ("l12", PROMO, "And it's free to start."),
    ("l13", PROMO, "Sir Jee. Start learning today at sirjee dot vercel dot app."),
]


def main() -> None:
    load_dotenv(sys.argv[1])
    out = Path(sys.argv[2])
    out.mkdir(parents=True, exist_ok=True)
    keys = [k for k in (os.getenv("GOOGLE_API_KEY"), os.getenv("GOOGLE_API_KEY_2"), os.getenv("GOOGLE_API_KEY_3")) if k]
    if not keys:
        sys.exit("no GOOGLE_API_KEY in .env")
    clients = [genai.Client(api_key=k) for k in keys]  # held: a temporary client closes mid-request
    config = types.GenerateContentConfig(
        response_modalities=["AUDIO"],
        speech_config=types.SpeechConfig(
            voice_config=types.VoiceConfig(prebuilt_voice_config=types.PrebuiltVoiceConfig(voice_name=VOICE))
        ),
    )
    for lid, style, text in LINES:
        path = out / f"{lid}.wav"
        if path.exists():
            print(f"{lid}: cached")
            continue
        pcm = None
        for attempt in range(6):
            client = clients[attempt % len(clients)]
            try:
                resp = client.models.generate_content(
                    model=MODEL, contents=f"{style}\n\n{text}", config=config
                )
                parts = resp.candidates[0].content.parts if resp.candidates else []
                pcm = next((p.inline_data.data for p in parts if getattr(p, "inline_data", None)), None)
                if pcm:
                    break
                print(f"{lid}: no audio part, retrying")
            except Exception as e:  # quota / transient: rotate key and back off
                print(f"{lid}: key #{attempt % len(keys) + 1} failed: {str(e)[:120]}")
                time.sleep(4)
        if not pcm:
            sys.exit(f"{lid}: synthesis failed")
        with wave.open(str(path), "wb") as wf:
            wf.setnchannels(1)
            wf.setsampwidth(2)
            wf.setframerate(24000)
            wf.writeframes(pcm)
        print(f"{lid}: {len(pcm) / 48000:.2f}s")


if __name__ == "__main__":
    main()
