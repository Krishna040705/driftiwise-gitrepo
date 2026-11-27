#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

if [ ! -f "$ROOT_DIR/.env" ]; then
  cp "$ROOT_DIR/.env.example" "$ROOT_DIR/.env"
  echo "Created .env from .env.example."
fi

echo "Starting DRIFTWISE via Docker Compose..."
cd "$ROOT_DIR"
docker compose up --build -d
docker compose ps
echo "Frontend: http://localhost:5173"
echo "Backend Swagger: http://localhost:8000/docs"
echo "Health: http://localhost:8000/health"
