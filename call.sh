#!/usr/bin/env bash
# Claude Code calls you on Telegram and talks with its own voice (/voice call).
#
#   ./call.sh [CLAUDE_PID]   place the call; run it in the BACKGROUND and end Claude's turn
#   ./call.sh hangup         hang up politely (leave_call)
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
set -u
# macOS has neither PipeWire nor /proc: the Mac version does the same job (README, macOS)
if [ "$(uname -s)" = Darwin ]; then exec "$(dirname "$0")/macos/call.sh" "$@"; fi
shopt -s lastpipe
cd "$(dirname "$0")" || exit 1
DIR=$PWD
# shellcheck source=/dev/null
if [ -f .env ]; then set -a; . ./.env; set +a; fi
PY=${PY:-.venv/bin/python}
TYPE_INTO=${TYPE_INTO:-$DIR/type_into.py}
PIDFILE=${CALL_PIDFILE:-$DIR/.call.pid}
export CALL_PIDFILE=$PIDFILE

case "${1:-}" in
  -h|--help) sed -n '2,15p' "$0" | sed 's/^# \{0,1\}//'; exit 0 ;;
  hangup)
    [ -s "$PIDFILE" ] || { echo "no call in progress"; exit 1; }
    kill -INT "$(cat "$PIDFILE")" && echo "hanging up"
    exit ;;
esac

find_claude() {
  local p=$$
  while [ "${p:-0}" -gt 1 ]; do
    [ -f "$HOME/.claude/sessions/$p.json" ] && { echo "$p"; return; }
    p=$(awk '{print $4}' "/proc/$p/stat" 2>/dev/null)
  done
  return 1
}
CLAUDE_PID=${1:-$(find_claude)} ||
  { echo "usage: call.sh [CLAUDE_PID] (could not find the Claude Code session pid)" >&2; exit 2; }
[ -d "/proc/$CLAUDE_PID" ] || { echo "no process $CLAUDE_PID" >&2; exit 2; }
[ -s "$PIDFILE" ] && kill -0 "$(cat "$PIDFILE")" 2>/dev/null &&
  { echo "a call is already in progress" >&2; exit 2; }

type_into() {  # type a line into Claude's terminal (root: TIOCSTI), see README, Security
  sudo -n python3 -I "$TYPE_INTO" --wait-idle "${TYPE_WAIT:-20}" "$CLAUDE_PID" "$1"
}

# optional hooks, e.g. stop another process that uses the same Telegram session
if [ -n "${BEFORE_CALL:-}" ]; then eval "$BEFORE_CALL"; fi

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
  if [ -n "${AFTER_CALL:-}" ]; then eval "$AFTER_CALL"; fi
}
trap restore EXIT

for s in claude_ear claude_mouth; do
  pactl list short sinks | awk '{print $2}' | grep -qx "$s" ||
    pactl load-module module-null-sink sink_name="$s" sink_properties=device.description="$s" >/dev/null
done
# Claude Code uses the default devices: it speaks into claude_mouth, listens to claude_ear
pactl set-default-sink claude_mouth
pactl set-default-source claude_ear.monitor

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
