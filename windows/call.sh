#!/usr/bin/env bash
# Windows, from Git Bash (the shell Claude Code runs commands in on Windows):
#
#   windows/call.sh [CLAUDE_PID]   place the call; run it in the BACKGROUND and end Claude's turn
#   windows/call.sh hangup         hang up politely
#   windows/call.sh --help         all commands
#
# A thin wrapper around windows/call.py with the repo's venv Python.
cd "$(dirname "$0")/.." || exit 1
PY=${WIN_PY:-.venv/Scripts/python.exe}
exec "$PY" -I windows/call.py "$@"
