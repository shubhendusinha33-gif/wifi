#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "$0")" && pwd)"
cd "$ROOT"

if [[ ! -x "$ROOT/.venv/bin/python" ]]; then
  echo "Run ./run-sample.sh once first (creates local .venv)."
  exit 1
fi

shopt -s nullglob
files=("$ROOT"/footage/*.mp4 "$ROOT"/footage/*.MP4)
if [[ ${#files[@]} -eq 0 ]]; then
  echo "No MP4 files in footage/"
  echo "Export a clip from gCMOB / NVR, copy it here, then run again."
  exit 1
fi

CFG="$ROOT/configs/live_store.example.json"
if [[ -f "$ROOT/configs/my_store.json" ]]; then
  CFG="$ROOT/configs/my_store.json"
fi

for f in "${files[@]}"; do
  stem="$(basename "$f")"
  stem="${stem%.*}"
  echo "Analyzing $stem"
  "$ROOT/.venv/bin/python" -m rvi.cli analyze --config "$CFG" --video "$f" --out "$ROOT/outputs/$stem"
done
echo "Reports are in $ROOT/outputs/"
