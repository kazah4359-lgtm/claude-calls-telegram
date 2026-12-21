#!/usr/bin/env bash
# The wrapper moved to ../claude.sh (it works on Linux too). This stays so an existing
# `alias claude=.../macos/claude.sh` keeps working.
# follow symlinks (e.g. ~/bin/claude -> this file) to find the repo; no readlink -f on old macOS
src=$0
while [ -L "$src" ]; do
  d=$(cd "$(dirname "$src")" && pwd); src=$(readlink "$src")
  case $src in /*) ;; *) src=$d/$src ;; esac
done
exec "$(cd "$(dirname "$src")/.." && pwd)/claude.sh" "$@"
