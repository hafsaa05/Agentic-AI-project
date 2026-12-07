# Demo lesson (dev / zero-cost mode)

When `VITE_APP_MODE=dev`, the board replays a **fixed pre-recorded lesson** from
this folder instead of calling the LLM — real Sir Jee audio + quiz, **no AI
cost**, the same lesson every time.

Drop two files here:

| File            | What it is                                                        |
| --------------- | ----------------------------------------------------------------- |
| `recording.json`| A PII-stripped `ReplayDoc` (lesson + event timeline + meta).      |
| `audio.webm`    | Sir Jee's recorded narration (the tutor voice only — no student). |

## How to install one

Recordings already exist in the admin replay store (every live lesson is
recorded). Export one with the helper script from the repo root:

```bash
# list what's available
node scripts/export-demo-recording.mjs --api https://api.sirjee.com --admin <ADMIN_PASSWORD>

# export a specific recording into this folder (PII stripped)
node scripts/export-demo-recording.mjs --api https://api.sirjee.com --admin <ADMIN_PASSWORD> --id <recording_id>
```

Then set `VITE_APP_MODE=dev` in the project-root `.env` and run the app.

## Notes

- If these files are **absent**, dev mode still works: it falls back to the
  built-in sample lesson narrated by the browser's on-device voice.
- The script strips the student's name, mic transcript and chat from
  `recording.json`. The **audio** is the tutor voice only, but it may still
  *speak* the original learner's first name — pick a recording where that's
  acceptable if you plan to deploy this mode publicly.
- These are static assets served at `/demo-lesson/…`; no backend call is made.
