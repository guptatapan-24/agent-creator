#!/usr/bin/env bash
# Start the Agent Control Center. Usage: ./start.sh   (set REMAI_API_KEY first, or ACC_MOCK=1 to try it without a key)
set -e
cd "$(dirname "$0")"
python3 -m pip install -q -r requirements.txt
exec python3 server.py
