---
name: call-me
description: Call the user on Telegram and talk to them with this session's Claude Code voice (/voice call). Use when the user says "call me", "give me a ring", or when something important happens that they asked to be called about (a service is down, a long job failed or finished). For small things send a text message instead.
---

# Call the user on Telegram

`claude-calls-telegram` rings the user from a Telegram user account. When they pick up,
`/voice call` is typed into this session, so the voice in the call is you, with this
session's context and tools.

Install: copy this file to `~/.claude/skills/call-me/SKILL.md` and replace
`/path/to/claude-calls-telegram` with the real path of the repository.

## How to call

1. Know why you are calling. Your first sentence on the phone is the point:
   "Hi, the backup job failed an hour ago…". Never call without a reason unless the user asked.
2. Start the call **in the background** (`run_in_background: true`) and **end your turn
   right away**: no `sleep`, no polling, no follow-up checks in the same turn.
   ```
   /path/to/claude-calls-telegram/call.sh
   ```
   On Windows use `/path/to/claude-calls-telegram/windows/call.sh` instead (and
   `windows/call.sh hangup` below). On a Mac `call.sh` works as is. On Linux and on a Mac this
   session must have been started through `claude.sh` (the user's `claude` alias does that);
   if not, `call.sh` says so before ringing: tell the user. The script finds this session's pid
   by itself. `/voice call` can only start once your turn is over: if you keep working, the user
   picks up and hears silence.
3. The script rings for 45 s (`RING`), and when the user answers types `/voice call` here.
4. Talk. The user's words arrive as voice-call messages; answer briefly, your answers are spoken.
5. Hang up when the user says goodbye or the talk is done:
   ```
   /path/to/claude-calls-telegram/call.sh hangup
   ```
   This is a polite `leave_call`. The script then types `/voice hangup` here, because voice
   mode does not stop on its own when the Telegram call ends.

## After the call

- Wait for the background `call.sh` task to finish: it unloads the virtual sinks and restores the audio devices.
- On Windows the script restores the default devices itself; if they are still the
  virtual cables, run `windows/call.sh restore`. On a Mac, if they are still BlackHole,
  run `macos/call.sh restore`.
- Linux check: `pactl list short sinks | grep -c claude_` prints `0`, and `pactl get-default-source`
  is the normal microphone, not `claude_ear.monitor`.
- If voice mode is still on (it keeps using the speakers and microphone), run `/voice hangup`.

## No answer

The output says `ENDED no-answer`. Send a text instead and say what the call was about.
Call again only if it is urgent, at most once every 10 minutes.

## Rules

- Call only the configured `CALL_TO` (the user). Calling anyone else needs the user's explicit word.
- The voice assistant in the call has this session's access. It does not see instructions
  you wrote as text before the call (language, role, topics to avoid), so never call strangers.
- The voice assistant may claim it "cannot make calls". It is wrong: you are on a call.
- A second `/voice call` during a live call answers "Already on a call"; that is fine.
