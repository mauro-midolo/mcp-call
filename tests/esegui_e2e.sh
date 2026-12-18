#!/usr/bin/env bash
# Costruisce l'immagine dell'add-on e ci esegue dentro il test end-to-end
# (Asterisk reale + FRITZ!Box finto + Gemini finto + client MCP ufficiale).
set -euo pipefail
RADICE="$(cd "$(dirname "$0")/.." && pwd)"
IMMAGINE="${IMMAGINE:-telefonista-ai:test}"

# SALTA_BUILD=1 usa un'immagine già costruita (la CI la costruisce una volta e poi la pubblica)
if [ -z "${SALTA_BUILD:-}" ]; then
  docker build -t "$IMMAGINE" "$RADICE/telefonista_ai"
fi
docker run --rm -v "$RADICE:/src:ro" "$IMMAGINE" sh -c '
  /opt/venv/bin/pip install --quiet --no-cache-dir "mcp>=2,<3" &&
  cd /tmp && /opt/venv/bin/python -u /src/tests/harness.py'
