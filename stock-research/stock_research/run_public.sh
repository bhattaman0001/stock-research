#!/bin/bash
# Makes the app usable from your phone or by anyone you give the link to, while this Mac stays on.
#   1. starts the local model (Ollama) if it is not running
#   2. starts the app on this Mac only (127.0.0.1:8502, so it does not clash with run_dashboard.sh on 8501), with the passwords in .streamlit/secrets.toml
#   3. opens your permanent link through Tailscale Funnel (https://stock-helper.<your-tailnet>.ts.net),
#      or, if Tailscale is not set up, a temporary random Cloudflare link
#   4. keeps the Mac awake while it runs
# Stop everything with Ctrl+C.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
OLLAMA="$HOME/.local/ollama/ollama"
TUNNEL="$HOME/.local/cloudflared/cloudflared"
cd "$ROOT"

if [ ! -f .streamlit/secrets.toml ]; then
  echo "No .streamlit/secrets.toml: refusing to put the app on the internet without passwords." >&2; exit 1
fi
if ! curl -s http://127.0.0.1:11434/api/tags >/dev/null; then
  echo "Starting the local model (Ollama)..."
  OLLAMA_NUM_PARALLEL=2 OLLAMA_KEEP_ALIVE=30m "$OLLAMA" serve >/dev/null 2>&1 &
  sleep 3
fi
echo "Starting the app..."
STOCK_HELPER_PUBLIC=1 .venv/bin/streamlit run stock_research/app.py --server.address 127.0.0.1 --server.port 8502 --server.headless true \
  --browser.gatherUsageStats false >/tmp/stock-helper.log 2>&1 &
APP=$!
trap 'kill $APP 2>/dev/null' EXIT
for _ in $(seq 30); do curl -s http://127.0.0.1:8502/_stcore/health | grep -q ok && break; sleep 1; done

TS="$HOME/.local/tailscale"
if [ -x "$TS/tailscale" ] && [ -d "$TS/state" ]; then
  # Your permanent link, through Tailscale Funnel (free; the address never changes)
  if ! "$TS/tailscale" --socket="$TS/tailscaled.sock" status >/dev/null 2>&1; then
    "$TS/tailscaled" --tun=userspace-networking --statedir="$TS/state" --socket="$TS/tailscaled.sock" --port=0 >"$TS/tailscaled.log" 2>&1 &
    sleep 3
  fi
  NAME=$("$TS/tailscale" --socket="$TS/tailscaled.sock" status --json | python3 -c "import sys,json;print(json.load(sys.stdin)['Self']['DNSName'].rstrip('.'))")
  echo "Your permanent link: https://$NAME"
  caffeinate -i "$TS/tailscale" --socket="$TS/tailscaled.sock" funnel 8502
else
  # No Tailscale: a temporary random link through Cloudflare
  echo "Opening a temporary public link (look for the https://....trycloudflare.com line below)..."
  caffeinate -i "$TUNNEL" tunnel --no-autoupdate --url http://127.0.0.1:8502
fi
