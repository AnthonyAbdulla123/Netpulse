#!/usr/bin/env bash
cd "$(dirname "$0")"
# Optional: paste your Anthropic API key below to turn on the AI agent
NETPULSE_KEY="PASTE_KEY_HERE"
[ "$NETPULSE_KEY" != "PASTE_KEY_HERE" ] && export ANTHROPIC_API_KEY="$NETPULSE_KEY"

if [ ! -d venv ]; then
  echo "Setting up NetPulse for the first time..."
  python3 -m venv venv || { echo "Python 3 not found. Install it from python.org"; exit 1; }
  source venv/bin/activate
  pip install -r requirements.txt
else
  source venv/bin/activate
fi
( sleep 2; open http://localhost:8000 2>/dev/null || xdg-open http://localhost:8000 2>/dev/null ) &
python app.py
