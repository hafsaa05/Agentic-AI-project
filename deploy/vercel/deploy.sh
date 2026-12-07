#!/usr/bin/env bash
# Deploy the backend to Vercel as a serverless Python function.
#
#   bash deploy/vercel/deploy.sh
#
# Free, no card. The price is the live voice tutor: /ws/voice needs a socket
# held open for the whole lesson, and a Vercel function cannot hold one. The
# board notices the socket failing and switches to the stored narration audio
# (useNarrationFallback), so lessons still draw and speak. Voice questions and
# the voice-driven quiz do not work on this deploy.
#
# Everything else is plain request/response against MongoDB and fits: lesson
# generation (24-54s measured, under maxDuration 300), auth, history, replays,
# admin, /api/narration.
#
# The project is linked once (`vercel link` inside deploy/vercel) and its env
# vars live in the Vercel dashboard — this script never reads or uploads .env.
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT="$(cd "$HERE/../.." && pwd)"

# Vercel uploads only this directory, so the package has to sit inside it.
rm -rf "$HERE/backend"
cp -r "$ROOT/backend" "$HERE/backend"
rm -rf "$HERE/backend/tests"
find "$HERE/backend" -name __pycache__ -type d -prune -exec rm -rf {} +

cd "$HERE"
vercel deploy --prod --yes "$@"
