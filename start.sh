#!/usr/bin/env bash
# Fotobuch-App starten: richtet beim ersten Mal eine virtuelle Umgebung ein
# und öffnet die Anwendung im Browser (nur lokal, 127.0.0.1).
set -euo pipefail
cd "$(dirname "$0")"

if [ ! -d .venv ]; then
  python3 -m venv .venv
fi
# shellcheck disable=SC1091
source .venv/bin/activate
pip install --quiet --upgrade pip
pip install --quiet -r requirements.txt

PORT="${1:-8765}"
URL="http://127.0.0.1:${PORT}"

( sleep 2; xdg-open "$URL" >/dev/null 2>&1 || true ) &
echo "Fotobuch läuft auf $URL  (Beenden mit Strg+C)"
exec python -m app.main "$PORT"
