#!/usr/bin/env bash
# Claude Code calls you on Telegram and talks with its own voice (/voice call).
#
#   ./call.sh [CLAUDE_PID]   place the call; run it in the BACKGROUND and end Claude's turn
#   ./call.sh hangup         hang up politely (leave_call)
#   ./call.sh --check        offline self-check: pactl, the claude.sh wrapper, env, session
#   ./call.sh --help
#
# CLAUDE_PID: pid of the `claude` process whose voice goes on the call. If omitted,
# the script walks up its own parents until it finds ~/.claude/sessions/<pid>.json,
# i.e. the Claude Code session that started it.
#
# Flow: create null sinks claude_ear/claude_mouth and make them the default devices,
# ring CALL_TO, type `/voice call` into Claude when the person picks up, type
# `/voice hangup` when the call ends (Claude's voice mode does not stop by itself),
# then unload the sinks and restore the previous default devices.
# Typing needs Claude Code to run inside the wrapper ./claude.sh. No sudo, no TIOCSTI.
set -u
# macOS has neither PipeWire nor /proc: the Mac version does the same job (README, macOS)
if [ "$(uname -s)" = Darwin ]; then exec "$(dirname "$0")/macos/call.sh" "$@"; fi
shopt -s lastpipe
cd "$(dirname "$0")" || exit 1
DIR=$PWD
# shellcheck source=/dev/null
if [ -f .env ]; then set -a; . ./.env; set +a; fi
PY=${PY:-.venv/bin/python}
# TYPE_INTO used to point at a root-owned copy of the old sudo script: never run that
if [ -n "${TYPE_INTO:-}" ]; then
  echo "note: TYPE_INTO in .env is no longer used (no sudo now), remove it (README, Upgrading from the sudo version)" >&2
fi
TYPE_INTO=$DIR/type_into.py
PIDFILE=${CALL_PIDFILE:-$DIR/.call.pid}
export CALL_PIDFILE=$PIDFILE

find_claude() {
  local p=$$
  while [ "${p:-0}" -gt 1 ]; do
    [ -f "$HOME/.claude/sessions/$p.json" ] && { echo "$p"; return; }
    p=$(awk '{print $4}' "/proc/$p/stat" 2>/dev/null)
  done
  return 1
}

case "${1:-}" in
  -h|--help) sed -n '2,17p' "$0" | sed 's/^# \{0,1\}//'; exit 0 ;;
  --check)
    ok=0
    if command -v pactl >/dev/null; then echo "pactl         ok"
    else echo "pactl         MISSING (install pipewire-pulse or pulseaudio-utils)"; ok=1; fi
    if pid=$(find_claude); then
      if pipe=$(python3 -I "$TYPE_INTO" --find "$pid"); then echo "claude.sh     ok, pipe $pipe"
      else echo "claude.sh     NOT USED: ${pipe#no pipe: }"; ok=1; fi
    else
      echo "claude.sh     not run from a Claude Code session, not checked"
    fi
    "$PY" -I call.py --check || ok=1
    exit "$ok" ;;
  hangup)
    # after a crash the pid in the file may belong to another program by now
    pid=$(cat "$PIDFILE" 2>/dev/null)
    tr '\0' ' ' 2>/dev/null <"/proc/${pid:-none}/cmdline" | grep -q 'call\.py' ||
      { echo "no call in progress"; exit 1; }
    kill -INT "$pid" && echo "hanging up"
    exit ;;
esac

CLAUDE_PID=${1:-$(find_claude)} ||
  { echo "usage: call.sh [CLAUDE_PID] (could not find the Claude Code session pid)" >&2; exit 2; }
[ -d "/proc/$CLAUDE_PID" ] || { echo "no process $CLAUDE_PID" >&2; exit 2; }
# One call at a time, also with antigravity/call.sh: they share the Telegram session and the
# default audio devices. The lock goes away with the processes, whatever happens to them.
exec 9>"$DIR/.call.lock"
flock -n 9 || { echo "a call is already in progress" >&2; exit 2; }
# find out before the phone rings, not after: no wrapper, nothing can type /voice call
if ! msg=$(python3 -I "$TYPE_INTO" --find "$CLAUDE_PID"); then
  echo "${msg#no pipe: }" >&2; exit 2
fi

type_into() {  # type a line into Claude through the claude.sh wrapper's pipe, see README
  python3 -I "$TYPE_INTO" --wait-idle "${TYPE_WAIT:-20}" "$CLAUDE_PID" "$1"
}

# optional hooks, e.g. stop another process that uses the same Telegram session
if [ -n "${BEFORE_CALL:-}" ]; then eval "$BEFORE_CALL" 9>&-; fi

OLD_SINK=$(pactl get-default-sink); OLD_SRC=$(pactl get-default-source)
# shellcheck disable=SC2317  # called via trap
restore() {
  # Unloading matters: while the sinks exist, WirePlumber may keep the microphone
  # on claude_ear.monitor even after the default source is switched back.
  for m in $(pactl list short modules | awk '/sink_name=claude_(ear|mouth)/{print $1}'); do
    pactl unload-module "$m"
  done
  pactl set-default-sink "$OLD_SINK" 2>/dev/null
  pactl set-default-source "$OLD_SRC" 2>/dev/null
  rm -f "$PIDFILE"
  if [ -n "${AFTER_CALL:-}" ]; then eval "$AFTER_CALL" 9>&-; fi
}
trap restore EXIT

for s in claude_ear claude_mouth; do
  pactl list short sinks | awk '{print $2}' | grep -qx "$s" ||
    pactl load-module module-null-sink sink_name="$s" sink_properties=device.description="$s" >/dev/null
done
# Claude Code uses the default devices: it speaks into claude_mouth, listens to claude_ear
pactl set-default-sink claude_mouth
pactl set-default-source claude_ear.monitor

# Stopped from outside (e.g. as a background task): hang up, then go on to the end as usual,
# otherwise the call stays up without sound and Claude's voice mode keeps your microphone
trap 'kill -INT "$(cat "$PIDFILE" 2>/dev/null)" 2>/dev/null' TERM INT HUP
answered=0
"$PY" -I call.py 2>call.err | while read -r ev rest; do
  echo "$(date +%T) $ev $rest"
  if [ "$ev" = ANSWERED ]; then
    answered=1
    type_into "/voice call"
  fi
done

# The Telegram call is over, but Claude's voice mode is not: it would keep talking
# to whatever the default devices become. Stop it before the sinks go away.
if [ "$answered" = 1 ]; then
  type_into "/voice hangup" ||
    echo "$(date +%T) could not type /voice hangup, do it by hand in the Claude session" >&2
  sleep 1
fi
echo "$(date +%T) call finished"
[ -s call.err ] && tail -n 5 call.err
exit 0
