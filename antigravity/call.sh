#!/usr/bin/env bash
# Google Antigravity CLI (`agy`) calls you on Telegram and talks via `/voice live` (Gemini Live).
# Isolated from Claude Code (uses agy_ear/agy_mouth sinks, runs agy in a PTY — no sudo/TIOCSTI needed).
#
#   ./call.sh [agy_args...]   place the call; spawns agy in a PTY (e.g. ./call.sh -r <conv_id>)
#   ./call.sh --dry-run       test agy /voice live in PTY without placing a Telegram call
#   ./call.sh --check         check env, session file, audio sinks
#   ./call.sh --whoami        print which Telegram account TG_SESSION is
#   ./call.sh hangup          hang up politely (leave_call)
#   ./call.sh --help
set -u
cd "$(dirname "$0")" || exit 1
DIR=$PWD
PARENT=$(dirname "$DIR")

# Load repo-root .env first as fallback, then antigravity/.env overrides it
# shellcheck source=/dev/null
if [ -f "$PARENT/.env" ]; then set -a; . "$PARENT/.env"; set +a; fi
# shellcheck source=/dev/null
if [ -f "$DIR/.env" ]; then set -a; . "$DIR/.env"; set +a; fi

export AGY_CWD=${AGY_CWD:-$HOME}
if [ -z "${PY:-}" ]; then
  if [ -x "$DIR/.venv/bin/python" ]; then
    PY="$DIR/.venv/bin/python"
  else
    PY="$PARENT/.venv/bin/python"
  fi
fi
export PY
export CALL_PIDFILE=${CALL_PIDFILE:-$DIR/.call.pid}
SWITCH_DEFAULT_AUDIO=${SWITCH_DEFAULT_AUDIO:-1}

case "${1:-}" in
  -h|--help) sed -n '2,10p' "$0" | sed 's/^# \{0,1\}//'; exit 0 ;;
  --check|--whoami)
    exec "$PY" -I "$DIR/call.py" "$1"
    ;;
  hangup)
    # after a crash the pid in the file may belong to another program by now
    pid=$(cat "$CALL_PIDFILE" 2>/dev/null)
    tr '\0' ' ' 2>/dev/null <"/proc/${pid:-none}/cmdline" | grep -q 'call\.py' ||
      { echo "no call in progress"; exit 1; }
    kill -INT "$pid" && echo "hanging up"
    exit ;;
esac

# One call at a time, also with ../call.sh: they share the Telegram session and the default
# audio devices. The lock goes away with the processes, whatever happens to them.
exec 9>"$PARENT/.call.lock"
flock -n 9 || { echo "a call is already in progress" >&2; exit 2; }

if [ -n "${BEFORE_CALL:-}" ]; then eval "$BEFORE_CALL" 9>&-; fi

OLD_SINK=$(pactl get-default-sink 2>/dev/null || true)
OLD_SRC=$(pactl get-default-source 2>/dev/null || true)

# shellcheck disable=SC2317
restore() {
  for m in $(pactl list short modules 2>/dev/null | awk '/sink_name=agy_(ear|mouth)/{print $1}'); do
    pactl unload-module "$m" 2>/dev/null || true
  done
  if [ "$SWITCH_DEFAULT_AUDIO" = "1" ]; then
    [ -n "$OLD_SINK" ] && pactl set-default-sink "$OLD_SINK" 2>/dev/null || true
    [ -n "$OLD_SRC" ] && pactl set-default-source "$OLD_SRC" 2>/dev/null || true
  fi
  rm -f "$CALL_PIDFILE"
  if [ -n "${AFTER_CALL:-}" ]; then eval "$AFTER_CALL" 9>&-; fi
}
trap restore EXIT

for s in agy_ear agy_mouth; do
  pactl list short sinks | awk '{print $2}' | grep -qx "$s" ||
    pactl load-module module-null-sink sink_name="$s" sink_properties=device.description="$s" >/dev/null
done

if [ "$SWITCH_DEFAULT_AUDIO" = "1" ]; then
  pactl set-default-sink agy_mouth
  pactl set-default-source agy_ear.monitor
fi

mode=()
if [ "${1:-}" = "--dry-run" ]; then mode=(--dry-run); shift; fi
python3 -I "$DIR/pty_bridge.py" "${mode[@]}" -- "$@" &
BRIDGE=$!
# Stopped from outside (e.g. as a background task): let the bridge hang up and close agy first,
# otherwise the call would stay up without sound and without a way to end it
trap 'kill -TERM "$BRIDGE" 2>/dev/null' TERM INT HUP
while :; do
  wait "$BRIDGE"; rc=$?
  kill -0 "$BRIDGE" 2>/dev/null || break
done
exit "$rc"
