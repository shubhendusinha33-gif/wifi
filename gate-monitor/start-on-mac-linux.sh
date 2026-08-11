#!/usr/bin/env bash
# Gate Watch starter — does not install packages. Opens a local page.
cd "$(dirname "$0")"
PORT=8765
URL="http://127.0.0.1:${PORT}/"
if command -v python3 >/dev/null 2>&1; then
  (sleep 1; command -v xdg-open >/dev/null && xdg-open "$URL" || command -v open >/dev/null && open "$URL" || true) &
  exec python3 -m http.server "$PORT"
fi
echo "Python3 not found. Open this folder with any simple static file server, then visit $URL"
exit 1
