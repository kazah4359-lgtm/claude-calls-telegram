---
name: agy-call
description: Call the user on Telegram via Antigravity CLI (`/voice live` / Gemini Live) and control voice settings live mid-call. Use when the user asks to be called or wants to change voice, speed, or duplex during a call.
---

# Call the user on Telegram (Antigravity CLI)

`antigravity/call.sh` places a private Telegram voice call and bridges audio through two
virtual PipeWire/PulseAudio null sinks (`agy_ear` / `agy_mouth`) to an `agy` session
running inside a PTY — no `sudo` or `TIOCSTI` required.

Install:
1. Copy this file to `~/.gemini/config/skills/agy-call/SKILL.md` (or `.agents/skills/agy-call/SKILL.md`)
   and replace `/path/to/claude-calls-telegram` with your real repo path.
2. Copy `antigravity/examples/agent.md` to `~/.gemini/config/agents/tg-call/agent.md`
   and update the path to `ctl.sh` inside it.

## How to call

Start the call in the background:

```bash
/path/to/claude-calls-telegram/antigravity/call.sh
```

Resume an existing Antigravity conversation by voice:

```bash
/path/to/claude-calls-telegram/antigravity/call.sh -r <conversation_id>
```

## Live mid-call controls

Change voice, speed, volume, or duplex during an active call (add `--once` to skip saving to `.env`):

```bash
/path/to/claude-calls-telegram/antigravity/ctl.sh speaker Arlo   # male: Arlo, Finn, Gero, Olin
/path/to/claude-calls-telegram/antigravity/ctl.sh speaker Fola   # female: Fola, Lora, Cleo, Tari, Neno
/path/to/claude-calls-telegram/antigravity/ctl.sh speed 1.2
/path/to/claude-calls-telegram/antigravity/ctl.sh volume 90
/path/to/claude-calls-telegram/antigravity/ctl.sh duplex on
/path/to/claude-calls-telegram/antigravity/ctl.sh hangup
```

A new voice starts about 2 s after the current reply ends: Gemini Live fixes the voice when a
live session starts, so the bridge restarts live mode (the Telegram call stays up). The person on
the call can also send the calling account a Telegram message such as `Finn`, `female`,
`speed 1.3` or `voices`.

## Diagnostics

```bash
/path/to/claude-calls-telegram/antigravity/call.sh --check
/path/to/claude-calls-telegram/antigravity/call.sh --whoami
/path/to/claude-calls-telegram/antigravity/call.sh --dry-run
```

## Rules

- Only call the configured `CALL_TO` (yourself or someone who explicitly agreed).
- Keep `.env` and `*.session` private.
- After the call ends, `agy_ear`/`agy_mouth` sinks are unloaded automatically (`pactl list short sinks | grep -c agy_` should be `0`).
