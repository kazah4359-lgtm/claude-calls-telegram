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

While the call is up, the person you call (CALL_TO) can change the voice by sending this
account an ordinary Telegram text message, e.g. `Finn`, `голос Лора`, `женский`,
`скорость 1.3`, `громкость 80`, `голоса` (list). Set TG_CONTROL=0 to turn it off.
The message becomes a `/voice ...` command for pty_bridge.py (same `.ctl/` folder as ctl.sh).

Usage:
  call.py            place the call
  call.py --check    offline self-check: env, session file, audio devices
  call.py --whoami   connect briefly and print which Telegram account TG_SESSION is
  call.py --help
"""
import asyncio
import os
import re
import signal
import sys
import time

EAR, MOUTH = 'agy_ear', 'agy_mouth'
HERE = os.path.dirname(os.path.abspath(__file__))
PARENT = os.path.dirname(HERE)
CTL_DIR = os.path.join(HERE, '.ctl')

MALE = ('Arlo', 'Finn', 'Gero', 'Olin')
FEMALE = ('Fola', 'Lora', 'Cleo', 'Tari', 'Neno')
VOICES = MALE + FEMALE
VOICE_ALIASES = {v.lower(): v for v in VOICES}
VOICE_ALIASES.update({
    'арло': 'Arlo', 'финн': 'Finn', 'фин': 'Finn', 'геро': 'Gero', 'олин': 'Olin',
    'фола': 'Fola', 'лора': 'Lora', 'клео': 'Cleo', 'тари': 'Tari', 'нено': 'Neno',
})
HELP_TEXT = (
    'Голоса: мужские Arlo, Finn, Gero, Olin; женские Fola, Lora, Cleo, Tari, Neno.\n'
    'Напиши имя (Finn или Финн), «мужской», «женский», «скорость 1.3» или «громкость 80».\n'
    'Voices: male Arlo, Finn, Gero, Olin; female Fola, Lora, Cleo, Tari, Neno. '
    'Send a name, "male", "female", "speed 1.3" or "volume 80".'
)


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


def parse_control(text, current=None):
    """Turn a Telegram text message into (`/voice ...` command or None, reply text or None).

    Messages that are not about the voice return (None, None) and are left alone.
    """
    words = re.sub(r'[!?.,;:«»"]+$', '', text.strip().lower()).replace('ё', 'е').split()
    if not words or len(words) > 3:
        return None, None
    if words[0].startswith('/'):
        words[0] = words[0][1:]
    if words[0] in ('voice', 'голос', 'speaker') and len(words) > 1:
        words = words[1:]
    if words[0] in ('voices', 'голоса', 'help', 'помощь') and len(words) == 1:
        return None, HELP_TEXT
    if len(words) == 1 and words[0] in VOICE_ALIASES:
        name = VOICE_ALIASES[words[0]]
        return f'/voice speaker {name}', f'Меняю голос на {name}, через пару секунд после ответа.'
    if len(words) == 1 and words[0] in ('male', 'мужской', 'female', 'женский'):
        group = MALE if words[0] in ('male', 'мужской') else FEMALE
        idx = group.index(current) + 1 if current in group else 0
        name = group[idx % len(group)]
        return f'/voice speaker {name}', f'Меняю голос на {name}, через пару секунд после ответа.'
    if len(words) == 2 and words[0] in ('speed', 'скорость'):
        try:
            val = float(words[1].replace(',', '.'))
        except ValueError:
            return None, 'Скорость — число от 0.5 до 3, например «скорость 1.3».'
        if not 0.5 <= val <= 3.0:
            return None, 'Скорость — число от 0.5 до 3, например «скорость 1.3».'
        return f'/voice speed {val:g}', f'Скорость {val:g}.'
    if len(words) == 2 and words[0] in ('volume', 'громкость'):
        if not words[1].isdigit() or not 0 <= int(words[1]) <= 100:
            return None, 'Громкость — число от 0 до 100, например «громкость 80».'
        return f'/voice volume {int(words[1])}', f'Громкость {int(words[1])}.'
    return None, None


def queue_ctl(cmd):
    """Hand a command to pty_bridge.py the same way ctl.sh does (atomic rename into .ctl/)."""
    os.makedirs(CTL_DIR, exist_ok=True)
    stamp = f'{time.time_ns()}-{os.getpid()}'
    tmp = os.path.join(CTL_DIR, f'.tmp-{stamp}')
    with open(tmp, 'w', encoding='utf-8') as f:
        f.write(cmd + '\n')
    os.replace(tmp, os.path.join(CTL_DIR, f'{stamp}.cmd'))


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

    control = {'on': False, 'speaker': os.environ.get('VOICE_SPEAKER') or None}
    if os.environ.get('TG_CONTROL', '1') != '0':
        from telethon import events
        try:
            callee_id = await client.get_peer_id(to)
        except Exception as e:
            callee_id = None
            print(f'TG_CONTROL off: cannot resolve CALL_TO ({type(e).__name__}: {e})', file=sys.stderr)

        if callee_id is not None:
            @client.on(events.NewMessage(incoming=True, from_users=[callee_id]))
            async def _control(event):
                if not control['on'] or not event.is_private:  # not in groups you share
                    return
                cmd, answer = parse_control(event.raw_text or '', control['speaker'])
                if cmd:
                    queue_ctl(cmd)
                    if cmd.startswith('/voice speaker '):
                        control['speaker'] = cmd.split()[2]
                    print(f'CONTROL {cmd}', flush=True)
                if answer:
                    try:
                        await event.reply(answer)
                    except Exception:
                        pass
    loop = asyncio.get_running_loop()
    done = loop.create_future()   # the call ended on Telegram's side
    stop = loop.create_future()   # we want to hang up
    uid = None

    @calls.on_update(fl.chat_update(ChatUpdate.Status.DISCARDED_CALL | ChatUpdate.Status.BUSY_CALL))
    async def _ended(_, update: ChatUpdate):
        # somebody else calling this account meanwhile must not end our call
        if update.chat_id == uid and not done.done():
            done.set_result(str(update.status))

    for sig in (signal.SIGINT, signal.SIGTERM):
        loop.add_signal_handler(sig, lambda: stop.done() or stop.set_result('hangup'))

    await calls.start()
    try:
        uid = await calls.resolve_chat_id(to)
    except Exception as e:
        print(f'ENDED no-answer cannot find CALL_TO: {type(e).__name__}: {e}', flush=True)
        await client.disconnect()
        return 1
    print('CALLING', flush=True)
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
        print(f'ENDED no-answer {type(e).__name__}: {e}', flush=True)
        await client.disconnect()
        return 1

    lost = asyncio.ensure_future(connection_lost(calls, uid))
    try:
        if not done.done():  # record() would ring again if the call were already over
            await calls.record(to, RecordStream(audio=ear, audio_parameters=AudioQuality.HIGH))
        print('ANSWERED', flush=True)
        control['on'] = True
        await asyncio.wait({done, stop, lost}, timeout=maxlen, return_when=asyncio.FIRST_COMPLETED)
        why = (done.result() if done.done() else 'hangup' if stop.done()
               else 'connection lost' if lost.done() else 'maxlen')
    except Exception as e:
        why = f'error {type(e).__name__}: {e}'

    control['on'] = False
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
