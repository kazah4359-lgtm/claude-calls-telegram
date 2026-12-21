#!/usr/bin/env bash
# macOS: start Claude Code through a small terminal wrapper, so call.sh can type
# `/voice call` into it without sudo or Accessibility permission (see README, macOS).
#
#   macos/claude.sh [claude arguments...]
#
# Easiest: add to ~/.zshrc
#   alias claude=/path/to/claude-calls-telegram/macos/claude.sh
# Details: macos/claude.sh --wrapper-help
HERE="$(cd "$(dirname "$0")" && pwd)"
PY="$HERE/../.venv/bin/python"
[ -x "$PY" ] || PY=python3
exec "$PY" -I "$HERE/claude_pty.py" "$@"
