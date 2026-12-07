#!/usr/bin/env bash
# Start the API (port 8000) and the dashboard (port 5173). Ctrl+C stops both.
set -euo pipefail
root="$(cd "$(dirname "$0")/.." && pwd)"
if [ -d "$root/backend/.venv/Scripts" ]; then bin="$root/backend/.venv/Scripts"; else bin="$root/backend/.venv/bin"; fi
"$bin/logpulse" serve &
api=$!
trap 'kill $api 2>/dev/null' EXIT
cd "$root/frontend" && npm run dev
