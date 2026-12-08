#!/usr/bin/env bash
# Run every automated check: backend lint + tests (with coverage), frontend typecheck + tests + build.
# --e2e also runs the Playwright end-to-end tests (synthetic data); add --real to use the installed data.
set -euo pipefail
root="$(cd "$(dirname "$0")/.." && pwd)"
if [ -d "$root/backend/.venv/Scripts" ]; then bin="$root/backend/.venv/Scripts"; else bin="$root/backend/.venv/bin"; fi
cd "$root/backend"
"$bin/ruff" check logpulse tests
"$bin/python" -m pytest --cov=logpulse --cov-report=term-missing
cd "$root/frontend"
npm run typecheck
npm test
npm run build
for arg in "$@"; do [ "$arg" = "--real" ] && export E2E_REAL=1; done
for arg in "$@"; do [ "$arg" = "--e2e" ] && npm run e2e; done
echo "All checks passed."
