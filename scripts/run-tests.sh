#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

echo "Running Backend Tests..."
cd "$ROOT_DIR/backend"
.venv/bin/pytest -v app/tests/test_driftwise.py

echo "Running Frontend Tests & Build..."
cd "$ROOT_DIR/frontend"
npm run build
npm test
