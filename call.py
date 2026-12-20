#!/usr/bin/env python3
"""Place a private Telegram voice call from a user account and bridge its audio
to two PulseAudio/PipeWire null sinks, so Claude Code's `/voice call` can talk through it.

  the person you call  ->  sink `claude_ear`    (its monitor = Claude's microphone)
  Claude's voice       ->  sink `claude_mouth`  (its monitor = what the person hears)

Normally started by call.sh, which creates the sinks and types `/voice call` into Claude.

Prints one event per line on stdout:
  CALLING
  ANSWERED
  ENDED <reason>      reason: hangup | maxlen | no-answer ... | <Telegram status>
Exit code 0 means the call was answered.

Hang up politely (leave_call, not a dropped connection): SIGINT or SIGTERM,
e.g. `./call.sh hangup`.

Usage:
  call.py            place the call
  call.py --check    offline self-check: env, session file, audio devices
  call.py --help

Env (call.sh loads them from .env):
  TG_API_ID, TG_API_HASH   your own app credentials from https://my.telegram.org
  TG_SESSION               Telethon session of the calling account (default ./caller),
                           create it once with login.py
  CALL_TO                  user id or @username to call (required)
  RING                     seconds to ring before giving up (default 45)
  MAXLEN                   max call length in seconds (default 1800)
  CALL_PIDFILE             where to write this process' pid (default .call.pid)
"""
import asyncio
import os
import signal
import sys

EAR, MOUTH = 'claude_ear', 'claude_mouth'
HERE = os.path.dirname(os.path.abspath(__file__))


def load_env():
    """Read KEY=VALUE lines from .env next to this script; real env wins."""
    path = os.path.join(HERE, '.env')
    if not os.path.exists(path):
        return
    for line in open(path, encoding='utf-8'):
        line = line.strip()
        if not line or line.startswith('#') or '=' not in line:
            continue
        k, v = line.split('=', 1)
        os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


def need(name):
    v = os.environ.get(name)
    if not v:
        sys.exit(f'set {name} (see .env.example)')
    return v


def session_path():
    s = os.environ.get('TG_SESSION', 'caller')
    return s if os.path.isabs(s) else os.path.join(HERE, s)


def device(devices, ident):
    for d in devices:
        if f'"id":"{ident}"' in d.metadata:
            return d
    return None


def find_devices():
    from pytgcalls.media_devices import MediaDevices
    return (device(MediaDevices.microphone_devices(), f'{MOUTH}.monitor'),
            device(MediaDevices.speaker_devices(), EAR))


def check():
    ok = True
    for k in ('TG_API_ID', 'TG_API_HASH', 'CALL_TO'):
        print(f'{k:12} {"set" if os.environ.get(k) else "MISSING"}')
        ok &= bool(os.environ.get(k))
    sess = session_path() + '.session'
    there = os.path.exists(sess)
    print(f'{"session":12} {"found" if there else "MISSING, run login.py"}')
    ok &= there
    try:
        mouth, ear = find_devices()
        audio = 'ok' if mouth and ear else 'sinks not loaded yet (call.sh creates them)'
    except Exception as e:
        audio, ok = f'ERROR {type(e).__name__}: {e}', False
    print(f'{"audio":12} {audio}')
    return 0 if ok else 1


async def main():
    from telethon import TelegramClient
    from pytgcalls import PyTgCalls, filters as fl
    from pytgcalls.types import AudioQuality, CallConfig, ChatUpdate, RecordStream

    to = need('CALL_TO')
    to = int(to) if to.lstrip('-').isdigit() else to
    ring = int(os.environ.get('RING', '45'))
    maxlen = int(os.environ.get('MAXLEN', '1800'))
    mouth, ear = find_devices()
    if not (mouth and ear):
        sys.exit(f'no audio devices {MOUTH}/{EAR}: run call.sh (it creates the sinks)')

    client = TelegramClient(session_path(), int(need('TG_API_ID')), need('TG_API_HASH'))
    await client.connect()
    if not await client.is_user_authorized():
        await client.disconnect()
        sys.exit('session is not logged in: run login.py first')
    if (await client.get_me()).bot:
        await client.disconnect()
        sys.exit('this is a bot session: bots cannot make private calls, use a user account')
    await client.get_dialogs(limit=30)  # so a numeric peer id resolves
    calls = PyTgCalls(client)
    done = asyncio.get_running_loop().create_future()

    @calls.on_update(fl.chat_update(ChatUpdate.Status.DISCARDED_CALL | ChatUpdate.Status.BUSY_CALL))
    async def _ended(_, update: ChatUpdate):
        if not done.done():
            done.set_result(str(update.status))

    await calls.start()
    print('CALLING', flush=True)
    try:
        await calls.play(to, mouth, config=CallConfig(timeout=ring))
    except Exception as e:
        print(f'ENDED no-answer {type(e).__name__}: {e}', flush=True)
        await client.disconnect()
        return 1
    await calls.record(to, RecordStream(audio=ear, audio_parameters=AudioQuality.HIGH))
    print('ANSWERED', flush=True)

    # SIGINT/SIGTERM = hang up politely (leave_call), not just drop the connection
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        loop.add_signal_handler(sig, lambda: done.done() or done.set_result('hangup'))
    try:
        why = await asyncio.wait_for(done, maxlen)
    except asyncio.TimeoutError:
        why = 'maxlen'
    if why in ('hangup', 'maxlen'):
        try:
            await calls.leave_call(to)
        except Exception:
            pass
    print(f'ENDED {why}', flush=True)
    await client.disconnect()
    return 0


if __name__ == '__main__':
    if len(sys.argv) > 1 and sys.argv[1] in ('-h', '--help'):
        print(__doc__.strip())
        sys.exit(0)
    load_env()
    if len(sys.argv) > 1 and sys.argv[1] == '--check':
        sys.exit(check())
    if len(sys.argv) > 1:
        sys.exit(f'unknown argument {sys.argv[1]!r}, see --help')
    pidfile = os.environ.get('CALL_PIDFILE', os.path.join(HERE, '.call.pid'))
    with open(pidfile, 'w') as f:
        f.write(f'{os.getpid()}\n')
    try:
        sys.exit(asyncio.run(main()))
    finally:
        try:
            os.unlink(pidfile)
        except OSError:
            pass
