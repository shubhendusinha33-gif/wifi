#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "$0")" && pwd)"
cd "$ROOT"

if [[ -x "$ROOT/portable-python/bin/python3" ]]; then
  PY="$ROOT/portable-python/bin/python3"
elif command -v python3 >/dev/null 2>&1; then
  PY="python3"
else
  echo "Python 3 not found. See NO-ADMIN-SETUP.txt STEP 2."
  exit 1
fi

if [[ ! -x "$ROOT/.venv/bin/python" ]]; then
  echo "Creating local .venv in this folder (not a system install)..."
  "$PY" -m venv "$ROOT/.venv"
fi

"$ROOT/.venv/bin/python" -m pip install -r "$ROOT/requirements.txt"
"$ROOT/.venv/bin/python" -m rvi.cli sample --config "$ROOT/configs/sample_store.json" --out "$ROOT/outputs/sample"
echo "Certified report: $ROOT/outputs/sample/report/executive_report.html"
