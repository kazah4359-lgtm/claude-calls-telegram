#!/usr/bin/env python3
"""Place a private Telegram voice call from a user account and bridge its audio
to two PipeWire/PulseAudio null sinks (`agy_ear`, `agy_mouth`) for Antigravity CLI (`/voice live`).

  callee's voice  ->  sink `agy_ear`    (its monitor = agy's microphone)
  agy's voice     ->  sink `agy_mouth`  (its monitor = what the callee hears)

Prints one event per line on stdout:
  CALLING
  ANSWERED
  ENDED <reason>
Exit code 0 means the call was answered.

Usage:
  call.py            place the call
  call.py --check    offline self-check: env, session file, audio devices
  call.py --whoami   connect briefly and print which Telegram account TG_SESSION is
  call.py --help
"""
import asyncio
import os
import signal
import sys

EAR, MOUTH = 'agy_ear', 'agy_mouth'
HERE = os.path.dirname(os.path.abspath(__file__))
PARENT = os.path.dirname(HERE)


def _read_env_file(path):
    if not os.path.exists(path):
        return
    with open(path, encoding='utf-8') as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith('#') or '=' not in line:
                continue
            k, v = line.split('=', 1)
            os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


def load_env():
    """Load antigravity/.env first, then fall back to repo-root .env; real env always wins."""
    _read_env_file(os.path.join(HERE, '.env'))
    _read_env_file(os.path.join(PARENT, '.env'))


def need(name):
    v = os.environ.get(name)
    if not v:
        sys.exit(f'set {name} (see .env.example)')
    return v


def session_path():
    s = os.environ.get('TG_SESSION', '')
    if not s:
        # Default to ./caller, or reuse ../caller.session if already created by repo-root login.py
        if os.path.exists(os.path.join(HERE, 'caller.session')):
            s = os.path.join(HERE, 'caller')
        elif os.path.exists(os.path.join(PARENT, 'caller.session')):
            s = os.path.join(PARENT, 'caller')
        else:
            s = os.path.join(HERE, 'caller')
    s = os.path.expanduser(s)
    if s.endswith('.session'):
        s = s[:-8]
    if os.path.isabs(s):
        return s
    cand_here = os.path.join(HERE, s)
    if os.path.exists(cand_here + '.session'):
        return cand_here
    cand_parent = os.path.join(PARENT, s)
    if os.path.exists(cand_parent + '.session'):
        return cand_parent
    return cand_here


def device(devices, ident):
    for d in devices:
        if f'"id":"{ident}"' in d.metadata:
            return d
    return None


def find_devices():
    from pytgcalls.media_devices import MediaDevices
    return (
        device(MediaDevices.microphone_devices(), f'{MOUTH}.monitor'),
        device(MediaDevices.speaker_devices(), EAR),
    )


def check():
    ok = True
    for k in ('TG_API_ID', 'TG_API_HASH', 'CALL_TO'):
        present = bool(os.environ.get(k))
        print(f'{k:12} {"set" if present else "MISSING"}')
        ok &= present
    sess = session_path() + '.session'
    there = os.path.exists(sess)
    print(f'{"session":12} {"found (" + os.path.basename(sess) + ")" if there else "MISSING, run ../login.py"}')
    ok &= there
    try:
        mouth, ear = find_devices()
        audio = 'ok' if mouth and ear else 'sinks not loaded yet (call.sh creates agy_ear/agy_mouth)'
    except Exception as e:
        audio, ok = f'ERROR {type(e).__name__}: {e}', False
    print(f'{"audio":12} {audio}')
    return 0 if ok else 1


async def whoami():
    from telethon import TelegramClient
    client = TelegramClient(session_path(), int(need('TG_API_ID')), need('TG_API_HASH'))
    await client.connect()
    try:
        if not await client.is_user_authorized():
            sys.exit('session is not authorized: run ../login.py first')
        me = await client.get_me()
        uname = f'@{me.username}' if me.username else '(no username)'
        print(f'account: {me.first_name or ""} {me.last_name or ""} {uname} id={me.id} bot={bool(me.bot)}'.strip())
    finally:
        await client.disconnect()
    return 0


async def main():
    from telethon import TelegramClient
    from pytgcalls import PyTgCalls, filters as fl
    from pytgcalls.types import AudioQuality, CallConfig, ChatUpdate, RecordStream

    to_raw = need('CALL_TO')
    to = int(to_raw) if to_raw.lstrip('-').isdigit() else to_raw
    ring = int(os.environ.get('RING', '45'))
    maxlen = int(os.environ.get('MAXLEN', '1800'))

    mouth, ear = find_devices()
    if not (mouth and ear):
        sys.exit(f'no audio devices {MOUTH}/{EAR}: run call.sh (it creates the sinks)')

    client = TelegramClient(session_path(), int(need('TG_API_ID')), need('TG_API_HASH'))
    await client.connect()
    if not await client.is_user_authorized():
        await client.disconnect()
        sys.exit('session is not logged in: run ../login.py first')
    me = await client.get_me()
    if me.bot:
        await client.disconnect()
        sys.exit('bot sessions cannot make private calls; use a user account')
    if isinstance(to, int) and me.id == to:
        await client.disconnect()
        sys.exit(f'TG_SESSION ({me.id}) is the same account as CALL_TO ({to}); use a different account')

    await client.get_dialogs(limit=30)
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
    if len(sys.argv) > 1 and sys.argv[1] == '--whoami':
        sys.exit(asyncio.run(whoami()))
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
