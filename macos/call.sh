#!/usr/bin/env bash
# macOS (also run by ./call.sh on a Mac):
#
#   macos/call.sh [CLAUDE_PID]   place the call; run it in the BACKGROUND and end Claude's turn
#   macos/call.sh hangup         hang up politely
#   macos/call.sh --help         all commands
#
# A thin wrapper around macos/call.py with the repo's venv Python.
cd "$(dirname "$0")/.." || exit 1
PY=${PY:-.venv/bin/python}
exec "$PY" -I macos/call.py "$@"
