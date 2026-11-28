#!/usr/bin/env bash
# Film Sahnesi — web paneli (masaustu ile ayni islevler)
set -euo pipefail
cd "$(dirname "$0")"

PY="./venv/bin/python"
PIP="./venv/bin/pip"
if [[ ! -x "$PY" ]]; then
  echo
  echo "HATA: Kurulum yapilmamis. Once: ./setup.sh"
  echo
  exit 1
fi

"$PIP" install -q fastapi "uvicorn[standard]" 2>/dev/null || "$PIP" install fastapi "uvicorn[standard]"

exec "$PY" web_app.py
