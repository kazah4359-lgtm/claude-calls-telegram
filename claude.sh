#!/usr/bin/env bash
# Start Claude Code through a small terminal wrapper, so call.sh can type `/voice call`
# into it without sudo, TIOCSTI or any system setting (Linux and macOS, see README).
#
#   ./claude.sh [claude arguments...]
#
# Easiest: an alias, then open a new terminal and start `claude` as usual
#   Linux (bash): echo "alias claude='$PWD/claude.sh'" >> ~/.bashrc
#   macOS (zsh):  echo "alias claude='$PWD/claude.sh'" >> ~/.zshrc
# Details: ./claude.sh --wrapper-help
# follow symlinks (e.g. ~/bin/claude -> this file) to find the repo; no readlink -f on old macOS
src=$0
while [ -L "$src" ]; do
  d=$(cd "$(dirname "$src")" && pwd); src=$(readlink "$src")
  case $src in /*) ;; *) src=$d/$src ;; esac
done
HERE="$(cd "$(dirname "$src")" && pwd)"
py="$HERE/.venv/bin/python"  # not PY: that one may be exported, call.sh reads it
[ -x "$py" ] || py=python3
exec "$py" -I "$HERE/claude_pty.py" "$@"
