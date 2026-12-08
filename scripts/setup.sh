#!/usr/bin/env bash
# One-time setup on Linux/macOS/Git Bash: backend venv, frontend packages, datasets, database schema, ingestion.
# Usage: scripts/setup.sh [--skip-data]
set -euo pipefail
root="$(cd "$(dirname "$0")/.." && pwd)"

echo "== Backend (Python venv) =="
cd "$root/backend"
[ -d .venv ] || python3 -m venv .venv || python -m venv .venv
if [ -d "$root/backend/.venv/Scripts" ]; then bin="$root/backend/.venv/Scripts"; else bin="$root/backend/.venv/bin"; fi
"$bin/python" -m pip install --upgrade pip
"$bin/python" -m pip install -c requirements.lock -e ".[dev]"

echo "== Frontend (npm) =="
cd "$root/frontend"
npm ci

if [ "${1:-}" != "--skip-data" ]; then
  echo "== Datasets (official Zenodo archives, MD5-verified) =="
  "$bin/logpulse" fetch all
fi
"$bin/logpulse" init-db
if [ "${1:-}" != "--skip-data" ]; then
  echo "== Ingest (parse raw logs into DuckDB) =="
  "$bin/logpulse" ingest all
  echo "== Templates and analytics =="
  "$bin/logpulse" analyse all
  if "$bin/logpulse" fetch-annotations all; then "$bin/logpulse" evaluate-templates all;
  else echo "Template annotations not downloaded; accuracy check skipped."; fi
  echo "== Anomaly detection =="
  "$bin/logpulse" detect all
  "$bin/logpulse" evaluate-detection all
  echo "== Correlation =="
  "$bin/logpulse" correlate all
  "$bin/logpulse" evaluate-correlation all
  echo "== Prediction =="
  "$bin/logpulse" predict all
  "$bin/logpulse" evaluate-prediction all
  echo "== Root cause =="
  "$bin/logpulse" rca all
  "$bin/logpulse" evaluate-rca all
fi
echo "Setup complete. Start the app with: scripts/dev.sh"
