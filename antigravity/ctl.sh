#!/usr/bin/env bash
# Live mid-call voice control for Antigravity CLI (`/voice live`) via pty_bridge.py.
# Works inside sandboxes without sudo or TIOCSTI.
#
# Usage:
#   ./ctl.sh [--once] speaker <Arlo|Finn|Gero|Olin|Fola|Lora|Cleo|Tari|Neno>
#   ./ctl.sh [--once] speed <0.5..3.0>
#   ./ctl.sh [--once] volume <0..100>
#   ./ctl.sh [--once] duplex <on|off>
#   ./ctl.sh mute
#   ./ctl.sh hangup
set -euo pipefail

DIR="$(cd "$(dirname "$0")" && pwd)"
CTL_DIR="$DIR/.ctl"
ENV_FILE="$DIR/.env"

SAVE=1
if [ "${1:-}" = "--once" ]; then
  SAVE=0
  shift
fi

ACTION="${1:-}"
ARG="${2:-}"

usage() {
  sed -n '2,11p' "$0" | sed 's/^# \{0,1\}//'
  exit 1
}

# number <value> <low> <high>: a plain number in the range; "1,3" is taken as 1.3
number() {
  local v="${1/,/.}"
  [[ "$v" =~ ^[0-9]+(\.[0-9]+)?$ ]] &&
    awk -v v="$v" -v lo="$2" -v hi="$3" 'BEGIN { exit !(v + 0 >= lo && v + 0 <= hi) }' &&
    printf '%s\n' "$v"
}

save_env_key() {
  local key="$1" val="$2"
  [ "$SAVE" = "1" ] || return 0
  [ -f "$ENV_FILE" ] || return 0
  if grep -q "^${key}=" "$ENV_FILE"; then
    sed -i "s|^${key}=.*|${key}=${val}|" "$ENV_FILE"
  else
    printf '\n%s=%s\n' "$key" "$val" >> "$ENV_FILE"
  fi
}

inject_cmd() {
  local cmd="$1"
  mkdir -p "$CTL_DIR"
  local stamp tmp dst
  stamp="$(date +%s%N)-$$"
  tmp="$CTL_DIR/.tmp-${stamp}"
  dst="$CTL_DIR/${stamp}.cmd"
  printf '%s\n' "$cmd" > "$tmp"
  mv "$tmp" "$dst"

  local i=0
  while [ -e "$dst" ] && [ "$i" -lt 30 ]; do
    sleep 0.1
    i=$((i + 1))
  done
  if [ -e "$dst" ]; then
    rm -f "$dst"
    echo "warn: pty_bridge did not consume command (is a call running?)" >&2
    return 1
  fi
  return 0
}

case "$ACTION" in
  speaker|voice)
    [ -n "$ARG" ] || usage
    low="${ARG,,}"
    case "$low" in
      arlo) norm="Arlo" ;;
      finn) norm="Finn" ;;
      gero) norm="Gero" ;;
      olin) norm="Olin" ;;
      fola) norm="Fola" ;;
      lora) norm="Lora" ;;
      cleo) norm="Cleo" ;;
      tari) norm="Tari" ;;
      neno) norm="Neno" ;;
      *)
        echo "unknown voice '$ARG' (male: Arlo, Finn, Gero, Olin; female: Fola, Lora, Cleo, Tari, Neno)" >&2
        exit 2
        ;;
    esac
    save_env_key VOICE_SPEAKER "$norm"
    if inject_cmd "/voice speaker $norm"; then
      # Gemini Live fixes the voice when a live session starts, so pty_bridge.py restarts
      # live mode once the current reply is over. Do not claim the voice changed already.
      echo "voice change to $norm queued: it starts about 2 s after you finish speaking (live mode restarts, the call stays up)"
    else
      echo "saved VOICE_SPEAKER=$norm in .env (no active live call)"
    fi
    ;;
  speed)
    ARG=$(number "$ARG" 0.5 3) || { echo "speed must be a number from 0.5 to 3.0" >&2; exit 2; }
    save_env_key VOICE_SPEED "$ARG"
    if inject_cmd "/voice speed $ARG"; then
      echo "speed switched live to ${ARG}x"
    else
      echo "saved VOICE_SPEED=$ARG in .env (no active live call)"
    fi
    ;;
  volume)
    ARG=$(number "$ARG" 0 100) || { echo "volume must be a number from 0 to 100" >&2; exit 2; }
    if inject_cmd "/voice volume $ARG"; then
      echo "volume set live to $ARG"
    fi
    ;;
  duplex)
    case "${ARG,,}" in
      on|1|true) val="on"; env_val="1" ;;
      off|0|false) val="off"; env_val="0" ;;
      *) usage ;;
    esac
    save_env_key VOICE_DUPLEX "$env_val"
    if inject_cmd "/voice duplex $val"; then
      echo "duplex switched live to $val"
    else
      echo "saved VOICE_DUPLEX=$env_val in .env (no active live call)"
    fi
    ;;
  mute)
    inject_cmd "/voice mute" && echo "toggled mute"
    ;;
  hangup)
    exec "$DIR/call.sh" hangup
    ;;
  *)
    usage
    ;;
esac
