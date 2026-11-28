#!/usr/bin/env bash
# tamo → GitHub (public). Requires: gh auth login -h github.com
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"

if ! gh auth status -h github.com &>/dev/null; then
  echo "Önce: gh auth login -h github.com"
  exit 1
fi

if gh repo view tameratalan/tamo &>/dev/null; then
  echo "Repo tameratalan/tamo zaten var — push ediliyor..."
  git remote remove tamo 2>/dev/null || true
  git remote add tamo "https://github.com/tameratalan/tamo.git"
  git push -u tamo main
else
  gh repo create tamo --public --source=. --remote=tamo --description "tamo — Film Sahnesi organik hit" --push
fi

echo "Bitti: https://github.com/tameratalan/tamo"