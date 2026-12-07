# Cloud Run, free tier only

Deployment target for a project that must not produce a bill.

## The one thing to understand first

**Google Cloud has no hard spend cap.** A budget alone only sends email. The
only mechanism that actually stops charges is unlinking the billing account
from the project, which is what `killswitch/main.py` does when spend passes
`$1`. `setup.sh` installs it *before* the service, so there is never a window
where the project can bill without a stop attached.

When it fires, the site goes down. That is the intent: for this project, down
is the correct response to a bill.

## Free tier, per month, per billing account

| Resource | Free allowance |
| --- | --- |
| Requests | 2,000,000 |
| vCPU | 180,000 vCPU-seconds |
| Memory | 360,000 GiB-seconds |
| Egress | **1 GiB from North America** |
| Cloud Build | 2,500 build-minutes (default pool only) |
| Artifact Registry | 0.5 GB storage |

At `--cpu 1 --memory 1Gi` the compute budget is:

- vCPU: `180,000 s` = **50 hours** of active instance time
- Memory: `360,000 / 1` = 100 hours

vCPU binds first. 50 hours/month buys roughly:

| Workload | Cost | Free plays/month |
| --- | --- | --- |
| `/api/generate-lesson` (~120 s) | 120 vCPU-s | ~1,500 |
| `/ws/voice` (10 min session) | 600 vCPU-s | ~300 |
| `/api/narration/...` cache hit | ~0.1 vCPU-s | effectively unlimited |

Compute is not your problem.

## Egress is your problem

`backend/tts.py` emits **uncompressed WAV** — 24 kHz, mono, 16-bit:

```
24,000 × 1 × 2 = 48,000 bytes/sec  =  48 KB per second of speech
```

A `detailed` lesson is 3-4 scenes × 2-4 steps ≈ 10 steps, each 1-4 sentences
(~12 s of audio):

```
10 steps × 12 s × 48 KB  ≈  6 MB per learner per lesson
1 GiB ÷ 6 MB             ≈  170 full lesson plays per month
```

Past that, egress bills at roughly **$0.12/GiB** — so ~10 GiB is about $1.20
and would trip the kill-switch.

`narration_api.py` already sends `Cache-Control: immutable, max-age=31536000`,
so a returning learner on the same device re-downloads nothing. The 170 figure
is *unique learner × unique lesson*, which for a student demo is generous. For
a class of 30 doing 5 lessons each, it is exactly on the line.

### If you outgrow it, in order of leverage

1. **Encode Opus instead of WAV** — 24 kbps is ~3 KB/s against WAV's 48 KB/s,
   a 16× cut, taking 170 plays to ~2,700. Browsers decode Opus-in-WebM
   natively. This is a change to `tts.py` and the `<audio>` source, and it is
   by far the highest-value fix.
2. **Put Cloudflare in front and cache `/api/narration/*`** — the immutable
   header is already correct for edge caching; it needs a Cache Rule because
   the route has no file extension. Cached bytes leave Cloudflare, not Google,
   so egress collapses to near zero. Note the free-plan 100 s origin timeout
   would break `/api/generate-lesson` unless that route stays direct or becomes
   an async job.
3. Serve narration from Cloudflare R2 (zero egress fees) instead of Mongo.

## Guardrails in `cloudbuild.yaml`

| Flag | Why |
| --- | --- |
| `--min-instances 0` | Idle costs nothing. Non-negotiable. |
| `--max-instances 2` | Default is 100. This is the blast-radius cap. |
| `--concurrency 20` | 2 × 20 = 40 simultaneous learners, then requests queue. |
| `--timeout 3600` | `/ws/voice` and the ~2 min generation both need it. |
| `--session-affinity` | Pins a WebSocket to its instance. |

**Never add `--no-cpu-throttling` or `--cpu-boost`.** Both bill CPU outside
request handling and turn a scale-to-zero service into an always-billed one.

`GLYPH_SYNTH_ENABLED=false` because `glyph_queue.py` drives Playwright and a
headless Chromium that the Dockerfile's runtime stage does not contain. Its own
docstring documents idling as the container default; misses still accumulate in
Mongo for a dev machine to drain.

## Running it

Billing must be **enabled** on the project first — Cloud Run cannot deploy
without it, even to use the free tier. Then:

```bash
bash deploy/cloudrun/setup.sh   # once: APIs, kill-switch, budget, secrets
make deploy                     # every time
```

`setup.sh` reads secrets out of your local `.env`. Without it the deploy would
silently fall back to `config.py` defaults — `MONGODB_URI` becomes
`mongodb://localhost:27017` and `JWT_SECRET` becomes the literal string
`change-this-in-production`.

## Checking spend

```bash
make cloud-cost      # current month, by service
make cloud-status    # is billing still attached?
```

If the kill-switch has fired, `cloud-status` prints `billingEnabled: false`.
Re-linking is deliberately manual — console, Billing, relink the account —
so a runaway cannot re-enable itself.
