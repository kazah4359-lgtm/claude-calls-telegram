#!/usr/bin/env python3
"""Place a private Telegram voice call from a user account and bridge its audio
to two PulseAudio/PipeWire null sinks, so Claude Code's `/voice call` can talk through it.

  the person you call  ->  sink `claude_ear`    (its monitor = Claude's microphone)
  Claude's voice       ->  sink `claude_mouth`  (its monitor = what the person hears)

Normally started by call.sh, which creates the sinks and types `/voice call` into Claude.
On Windows it is started by windows/call.py, and the two "sinks" are virtual audio cables
(VB-Audio), see README, Windows. On macOS by macos/call.py, with two BlackHole devices.

Prints one event per line on stdout:
  CALLING
  ANSWERED
  ENDED <reason>      reason: hangup | maxlen | no-answer ... | connection lost | error ... |
                      <Telegram status>
Exit code 0 means the call was answered.

Hang up politely (leave_call, not a dropped connection): SIGINT or SIGTERM,
e.g. `./call.sh hangup`, or create the hangup file (CALL_HANGUP_FILE, default .call.hangup),
which is how `windows/call.py hangup` does it.

Usage:
  call.py                 place the call
  call.py --check         offline self-check: env, session file, audio devices
  call.py --list-devices  print the audio devices Telegram calls can use
  call.py --help

Env (call.sh loads them from .env):
  TG_API_ID, TG_API_HASH   your own app credentials from https://my.telegram.org
  TG_SESSION               Telethon session of the calling account (default ./caller),
                           create it once with login.py
  CALL_TO                  user id or @username to call (required)
  RING                     seconds to ring before giving up (default 45)
  MAXLEN                   max call length in seconds (default 1800)
  CALL_PIDFILE             where to write this process' pid (default .call.pid)
  CALL_HANGUP_FILE         hang up when this file appears (default .call.hangup)
  MOUTH_DEVICE             microphone of the Telegram call, i.e. where Claude's voice comes
                           out (Linux: claude_mouth.monitor, Windows: CABLE Output,
                           macOS: BlackHole 2ch)
  EAR_DEVICE               speaker of the Telegram call, i.e. where the caller's voice goes
                           (Linux: claude_ear, Windows: CABLE-A Input, macOS: BlackHole 16ch)
"""
import asyncio
import os
import signal
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
WINDOWS = sys.platform == 'win32'
MACOS = sys.platform == 'darwin'
# Default devices of the Telegram call. Linux: monitors of the null sinks made by call.sh.
# Windows: two virtual audio cables, VB-CABLE and VB-CABLE A (see README, Windows).
# macOS: two BlackHole loopback devices, 2ch and 16ch (see README, macOS).
if WINDOWS:
    DEFAULT_MOUTH, DEFAULT_EAR = 'CABLE Output', 'CABLE-A Input'
elif MACOS:
    DEFAULT_MOUTH, DEFAULT_EAR = 'BlackHole 2ch', 'BlackHole 16ch'
else:
    DEFAULT_MOUTH, DEFAULT_EAR = 'claude_mouth.monitor', 'claude_ear'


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


def hangup_file():
    return os.environ.get('CALL_HANGUP_FILE') or os.path.join(HERE, '.call.hangup')


def session_path():
    s = os.environ.get('TG_SESSION', 'caller')
    return s if os.path.isabs(s) else os.path.join(HERE, s)


def device(devices, ident):
    """Find a device by its id in the metadata (PulseAudio name on Linux) or by its title.

    A title matches exactly, or starts with `ident`, so "CABLE Input" finds
    "CABLE Input (VB-Audio Virtual Cable)" but not "CABLE-A Input (...)".
    """
    devices = list(devices)
    for d in devices:
        if f'"id":"{ident}"' in d.metadata:
            return d
    want = ident.casefold()
    for test in (lambda t: t == want,
                 lambda t: t.startswith(want + ' ('),
                 lambda t: t.startswith(want)):
        hits = [d for d in devices if test((d.title or '').casefold())]
        if len(hits) == 1:
            return hits[0]
        if hits:
            names = ', '.join(repr(d.title) for d in hits)
            sys.exit(f'{ident!r} matches several audio devices: {names}; set the full name')
    return None


def device_names():
    return (os.environ.get('MOUTH_DEVICE') or DEFAULT_MOUTH,
            os.environ.get('EAR_DEVICE') or DEFAULT_EAR)


def find_devices():
    from pytgcalls.media_devices import MediaDevices
    mouth, ear = device_names()
    return (device(MediaDevices.microphone_devices(), mouth),
            device(MediaDevices.speaker_devices(), ear))


def list_devices():
    from pytgcalls.media_devices import MediaDevices
    mouth, ear = device_names()
    print(f'microphones (MOUTH_DEVICE, now {mouth!r}):')
    for d in MediaDevices.microphone_devices():
        print(f'  {d.title!r}  {d.metadata}')
    print(f'speakers (EAR_DEVICE, now {ear!r}):')
    for d in MediaDevices.speaker_devices():
        print(f'  {d.title!r}  {d.metadata}')
    return 0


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
        if mouth and ear:
            audio = 'ok'
        elif WINDOWS:
            audio, ok = ('virtual cables not found, install VB-CABLE and VB-CABLE A '
                         'or set MOUTH_DEVICE/EAR_DEVICE (see --list-devices)'), False
        elif MACOS:
            audio, ok = ('BlackHole devices not found, install BlackHole 2ch and 16ch '
                         'or set MOUTH_DEVICE/EAR_DEVICE (see --list-devices)'), False
        else:
            audio = 'sinks not loaded yet (call.sh creates them)'
    except Exception as e:
        audio, ok = f'ERROR {type(e).__name__}: {e}', False
    print(f'{"audio":12} {audio}')
    return 0 if ok else 1


async def discard(calls, uid, missed):
    """Tell Telegram the call is over. Only for a call that leave_call() cannot end: while it
    still rings (py-tgcalls 3.0.1 makes leave_call() wait for play(), i.e. for an answer), or
    when its connection is already gone. Without this the phone would keep ringing."""
    try:
        await asyncio.wait_for(calls._app.discard_call(uid, missed), 5)
    except Exception as e:
        print(f'could not tell Telegram to end the call: {type(e).__name__}: {e}', file=sys.stderr)


async def connection_lost(calls, uid):
    """Return when the call has vanished: py-tgcalls 3.0.1 sends no update for a lost connection."""
    misses = 0
    while misses < 2:
        await asyncio.sleep(2)
        try:
            misses = 0 if uid in await calls.calls else misses + 1
        except Exception as e:  # never drop a good call because this check failed
            print(f'connection check is off: {type(e).__name__}: {e}', file=sys.stderr)
            await asyncio.Event().wait()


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
        names = '/'.join(device_names())
        hint = ('install the virtual devices or set MOUTH_DEVICE/EAR_DEVICE, see call.py '
                '--list-devices' if WINDOWS or MACOS else 'run call.sh (it creates the sinks)')
        sys.exit(f'no audio devices {names}: {hint}')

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
    loop = asyncio.get_running_loop()
    done = loop.create_future()   # the call ended on Telegram's side
    stop = loop.create_future()   # we want to hang up
    uid = None

    @calls.on_update(fl.chat_update(ChatUpdate.Status.DISCARDED_CALL | ChatUpdate.Status.BUSY_CALL))
    async def _ended(_, update: ChatUpdate):
        # somebody else calling this account meanwhile must not end our call
        if update.chat_id == uid and not done.done():
            done.set_result(str(update.status))

    # SIGINT/SIGTERM or the hangup file = hang up politely, also while it still rings
    def hangup():
        if not stop.done():
            stop.set_result('hangup')

    for sig in (signal.SIGINT, signal.SIGTERM, getattr(signal, 'SIGBREAK', None)):
        if sig is None:
            continue
        try:
            loop.add_signal_handler(sig, hangup)
        except (NotImplementedError, RuntimeError):  # Windows event loops
            signal.signal(sig, lambda *_: loop.call_soon_threadsafe(hangup))

    async def watch_hangup_file():
        while not stop.done():
            if os.path.exists(hangup_file()):
                hangup()
            await asyncio.sleep(0.5)

    await calls.start()
    try:
        uid = await calls.resolve_chat_id(to)
    except Exception as e:
        print(f'ENDED no-answer cannot find CALL_TO: {type(e).__name__}: {e}', flush=True)
        await client.disconnect()
        return 1
    print('CALLING', flush=True)
    watcher = asyncio.ensure_future(watch_hangup_file())
    play = asyncio.ensure_future(calls.play(to, mouth, config=CallConfig(timeout=ring)))
    await asyncio.wait({play, stop}, return_when=asyncio.FIRST_COMPLETED)
    if not play.done():
        await discard(calls, uid, missed=True)
        await asyncio.wait({play}, timeout=2)
        play.cancel()
        print('ENDED hangup before an answer', flush=True)
        await client.disconnect()
        return 1
    try:
        play.result()
    except Exception as e:
        watcher.cancel()
        print(f'ENDED no-answer {type(e).__name__}: {e}', flush=True)
        await client.disconnect()
        return 1

    lost = asyncio.ensure_future(connection_lost(calls, uid))
    try:
        if not done.done():  # record() would ring again if the call were already over
            await calls.record(to, RecordStream(audio=ear, audio_parameters=AudioQuality.HIGH))
        print('ANSWERED', flush=True)
        await asyncio.wait({done, stop, lost}, timeout=maxlen, return_when=asyncio.FIRST_COMPLETED)
        why = (done.result() if done.done() else 'hangup' if stop.done()
               else 'connection lost' if lost.done() else 'maxlen')
    except Exception as e:
        why = f'error {type(e).__name__}: {e}'

    watcher.cancel()
    lost.cancel()
    if not done.done():
        try:
            await calls.leave_call(to)
        except Exception:  # the call is gone here, but maybe not on the phone
            await discard(calls, uid, missed=False)
    print(f'ENDED {why}', flush=True)
    await client.disconnect()
    return 0 if not why.startswith('error') else 1


if __name__ == '__main__':
    if len(sys.argv) > 1 and sys.argv[1] in ('-h', '--help'):
        print(__doc__.strip())
        sys.exit(0)
    load_env()
    if len(sys.argv) > 1 and sys.argv[1] == '--check':
        sys.exit(check())
    if len(sys.argv) > 1 and sys.argv[1] == '--list-devices':
        sys.exit(list_devices())
    if len(sys.argv) > 1:
        sys.exit(f'unknown argument {sys.argv[1]!r}, see --help')
    pidfile = os.environ.get('CALL_PIDFILE', os.path.join(HERE, '.call.pid'))
    with open(pidfile, 'w') as f:
        f.write(f'{os.getpid()}\n')
    try:
        os.unlink(hangup_file())  # a stale request from an earlier call
    except OSError:
        pass
    try:
        sys.exit(asyncio.run(main()))
    finally:
        for f in (pidfile, hangup_file()):
            try:
                os.unlink(f)
            except OSError:
                pass
