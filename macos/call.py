#!/usr/bin/env python3
"""macOS: Claude Code calls you on Telegram and talks with its own voice (/voice call).

  macos/call.sh [CLAUDE_PID]   place the call; run it in the BACKGROUND and end Claude's turn
  macos/call.sh hangup         hang up politely (leave_call)
  macos/call.sh restore        put your normal speakers and microphone back
  macos/call.sh --check        offline self-check: tools, devices, wrapper, env, session
  macos/call.sh --list-devices print the audio devices
  macos/call.sh --help

(./call.sh in the repo root runs this on a Mac, so the skill needs no change.)

CLAUDE_PID: pid of the Claude Code process whose voice goes on the call. If omitted,
the script walks up its own parents until it finds ~/.claude/sessions/<pid>.json,
i.e. the Claude Code session that started it.

The macOS counterpart of call.sh. macOS has no null sinks, so two virtual audio devices
of BlackHole do their job (BlackHole 2ch and BlackHole 16ch, see README, macOS). Each one
is a loop: what is played into it comes out of its microphone side.

  Claude speaks  -> MAC_PLAYBACK "BlackHole 2ch"  -> MOUTH_DEVICE  "BlackHole 2ch"  -> Telegram mic
  Telegram plays -> EAR_DEVICE   "BlackHole 16ch" -> MAC_RECORDING "BlackHole 16ch" -> Claude's mic

Flow: make MAC_PLAYBACK / MAC_RECORDING the macOS default output and input (Claude Code
uses the defaults; switched with SwitchAudioSource), ring CALL_TO, type `/voice call` into
Claude Code when the person picks up, type `/voice hangup` when the call ends, then put
your devices back. Typing needs Claude Code to run inside macos/claude.sh. No sudo, no
Accessibility permission, no system settings.
"""
import json
import os
import shutil
import signal
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)
from call import hangup_file, load_env  # noqa: E402


def _mac_type_into():
    # by path: the repo root has a type_into.py of its own (the Linux one)
    import importlib.util
    spec = importlib.util.spec_from_file_location('mac_type_into', os.path.join(HERE, 'type_into.py'))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


_ti = _mac_type_into()
NO_WRAPPER, alive, ancestors, find_pipe = _ti.NO_WRAPPER, _ti.alive, _ti.ancestors, _ti.find_pipe

STATE = os.path.join(ROOT, '.mac_audio_state.json')
DEFAULT_PLAYBACK = 'BlackHole 2ch'
DEFAULT_RECORDING = 'BlackHole 16ch'


def now():
    return time.strftime('%H:%M:%S')


def log(msg, err=False):
    print(f'{now()} {msg}', file=sys.stderr if err else sys.stdout, flush=True)


# ---------------------------------------------------------------- audio devices

def switch_audio():
    """Path of SwitchAudioSource (brew install switchaudio-osx), or None."""
    cand = os.environ.get('SWITCH_AUDIO') or shutil.which('SwitchAudioSource')
    if cand:
        return cand
    for d in ('/opt/homebrew/bin', '/usr/local/bin'):  # Homebrew, if PATH lacks it
        p = os.path.join(d, 'SwitchAudioSource')
        if os.access(p, os.X_OK):
            return p
    return None


def sas(*args):
    exe = switch_audio()
    if not exe:
        sys.exit('SwitchAudioSource not found: brew install switchaudio-osx (README, macOS)')
    r = subprocess.run([exe, *args], capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError(f'SwitchAudioSource {" ".join(args)}: {(r.stdout + r.stderr).strip()}')
    return r.stdout


def parse(out):
    """SwitchAudioSource -f json prints one JSON object per line."""
    devs = []
    for line in out.splitlines():
        line = line.strip()
        if not line.startswith('{'):
            continue
        try:
            devs.append(json.loads(line))
        except ValueError:  # a device name with a quote in it; skip that one
            pass
    return devs


def endpoints(kind):
    """kind: 'output' (playback) or 'input' (recording)."""
    return parse(sas('-a', '-t', kind, '-f', 'json'))


def current(kind):
    devs = parse(sas('-c', '-t', kind, '-f', 'json'))
    return devs[0] if devs else None


def set_device(kind, dev):
    sas('-t', kind, '-i', str(dev['id']))


def find_endpoint(kind, name, devs=None):
    """Same matching as call.py: exact name, then "name (...)", then prefix."""
    devs = endpoints(kind) if devs is None else devs
    want = name.casefold()
    for test in (lambda t: t == want,
                 lambda t: t.startswith(want + ' ('),
                 lambda t: t.startswith(want)):
        hits = [d for d in devs if test(d.get('name', '').casefold())]
        if len(hits) == 1:
            return hits[0]
        if hits:
            names = ', '.join(repr(h['name']) for h in hits)
            sys.exit(f'{name!r} matches several {kind} devices: {names}; set the full name')
    return None


def restore():
    """Put back the devices saved in STATE. Safe to run more than once."""
    if not os.path.exists(STATE):
        return False
    with open(STATE, encoding='utf-8') as f:
        saved = json.load(f)
    for kind, old in saved.items():
        if not old:
            continue
        try:
            devs = endpoints(kind)
            # ids can change after a reboot; the uid does not
            dev = (next((d for d in devs if d.get('uid') == old.get('uid')), None) or
                   next((d for d in devs if d.get('name') == old.get('name')), None))
            if dev:
                set_device(kind, dev)
            else:
                log(f'could not restore {kind} {old.get("name")!r}: device is gone', err=True)
        except Exception as e:
            log(f'could not restore {kind}: {e}', err=True)
    os.unlink(STATE)
    return True


def switch_to_blackhole(playback, recording):
    if os.path.exists(STATE):  # left over from a call that was killed
        restore()
    with open(STATE, 'w', encoding='utf-8') as f:
        json.dump({'output': current('output'), 'input': current('input')}, f)
    set_device('output', playback)
    set_device('input', recording)


# ---------------------------------------------------------------- Claude Code session

def sessions_dir():
    base = os.environ.get('CLAUDE_CONFIG_DIR') or os.path.join(os.path.expanduser('~'), '.claude')
    return os.path.join(base, 'sessions')


def find_claude():
    sdir = sessions_dir()
    for p in ancestors(os.getpid())[1:]:
        if os.path.exists(os.path.join(sdir, f'{p}.json')):
            return p
    return None


def type_into(pid, text):
    r = subprocess.run(
        [sys.executable, '-I', os.path.join(HERE, 'type_into.py'),
         '--wait-idle', os.environ.get('TYPE_WAIT', '20'), str(pid), text],
        capture_output=True, text=True, encoding='utf-8', errors='replace')
    for line in (r.stdout + r.stderr).splitlines():
        log(line)
    return r.returncode == 0


def hook(name):
    cmd = os.environ.get(name)
    if cmd:
        subprocess.run(cmd, shell=True)  # from your own .env, like eval in call.sh


# ---------------------------------------------------------------- commands

def pidfile():
    return os.environ.get('CALL_PIDFILE') or os.path.join(ROOT, '.call.pid')


def running_call():
    try:
        with open(pidfile()) as f:
            pid = int(f.read().strip())
    except (OSError, ValueError):
        return None
    return pid if alive(pid) else None


def hangup():
    pid = running_call()
    if not pid:
        print('no call in progress')
        return 1
    open(hangup_file(), 'w').close()  # call.py sees it and does leave_call
    print('hanging up')
    end = time.monotonic() + 10
    while alive(pid) and time.monotonic() < end:
        time.sleep(0.2)
    if alive(pid):  # still ringing: nothing to leave, just stop it
        try:
            os.kill(pid, signal.SIGTERM)
        except OSError:
            pass
    return 0


def devices():
    playback = os.environ.get('MAC_PLAYBACK') or DEFAULT_PLAYBACK
    recording = os.environ.get('MAC_RECORDING') or DEFAULT_RECORDING
    return playback, recording


def list_devices():
    playback, recording = devices()
    print(f'macOS output devices (MAC_PLAYBACK, now {playback!r}):')
    for d in endpoints('output'):
        print(f'  {d.get("name")!r}')
    print(f'macOS input devices (MAC_RECORDING, now {recording!r}):')
    for d in endpoints('input'):
        print(f'  {d.get("name")!r}')
    print()
    sys.stdout.flush()
    return subprocess.call([sys.executable, '-I', os.path.join(ROOT, 'call.py'), '--list-devices'])


def check():
    ok = True
    exe = switch_audio()
    print(f'{"switchaudio":13} {exe or "MISSING, brew install switchaudio-osx"}')
    if exe:
        playback, recording = devices()
        for kind, name, var in (('output', playback, 'MAC_PLAYBACK'),
                                ('input', recording, 'MAC_RECORDING')):
            found = find_endpoint(kind, name)
            print(f'{var:13} {repr(found["name"]) if found else f"{name!r} NOT FOUND"}')
            ok &= bool(found)
    else:
        ok = False
    claude = find_claude()
    if claude:
        pipe = find_pipe(claude)
        print(f'{"claude.sh":13} {"ok, pipe " + pipe if pipe else "NOT USED: " + NO_WRAPPER}')
        ok &= bool(pipe)
    else:
        print(f'{"claude.sh":13} not run from a Claude Code session, not checked')
    sys.stdout.flush()
    rc = subprocess.call([sys.executable, '-I', os.path.join(ROOT, 'call.py'), '--check'])
    return 0 if ok and rc == 0 else 1


def place_call(claude_pid):
    if not claude_pid:
        sys.exit('usage: macos/call.sh [CLAUDE_PID] (could not find the Claude Code session pid)')
    if not alive(claude_pid):
        sys.exit(f'no process {claude_pid}')
    if running_call():
        sys.exit('a call is already in progress')
    if not find_pipe(claude_pid):  # find out before the phone rings, not after
        sys.exit(NO_WRAPPER)

    playback_name, recording_name = devices()
    playback = find_endpoint('output', playback_name)
    recording = find_endpoint('input', recording_name)
    if not (playback and recording):
        missing = playback_name if not playback else recording_name
        sys.exit(f'audio device {missing!r} not found: install BlackHole (README, macOS) '
                 'or set MAC_PLAYBACK/MAC_RECORDING, see --list-devices')

    # Claude Code stops a background task with SIGTERM: hang up and restore all the same
    def stop(*_):
        raise KeyboardInterrupt
    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGHUP, stop)

    hook('BEFORE_CALL')
    answered = False
    proc = None
    try:
        # Claude Code uses the default devices: it speaks into the device that Telegram
        # records from, and listens to the device that Telegram plays into
        switch_to_blackhole(playback, recording)
        env = dict(os.environ, PYTHONIOENCODING='utf-8', CALL_PIDFILE=pidfile())
        with open(os.path.join(ROOT, 'call.err'), 'w', encoding='utf-8') as err:
            proc = subprocess.Popen([sys.executable, '-I', os.path.join(ROOT, 'call.py')],
                                    stdout=subprocess.PIPE, stderr=err, env=env,
                                    text=True, encoding='utf-8', errors='replace')
            try:
                for line in proc.stdout:
                    log(line.rstrip())
                    if line.split()[:1] == ['ANSWERED']:
                        answered = True
                        type_into(claude_pid, '/voice call')
                proc.wait()
            except KeyboardInterrupt:
                open(hangup_file(), 'w').close()
                try:
                    proc.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    proc.terminate()
                    proc.wait()

        # The Telegram call is over, but Claude's voice mode is not: it would keep
        # talking to whatever the default devices become. Stop it before switching back.
        if answered:
            if not type_into(claude_pid, '/voice hangup'):
                log('could not type /voice hangup, do it by hand in the Claude session', err=True)
            time.sleep(1)
    finally:
        signal.signal(signal.SIGTERM, signal.SIG_IGN)  # let the clean-up finish
        restore()
        hook('AFTER_CALL')
    log('call finished')
    try:
        with open(os.path.join(ROOT, 'call.err'), encoding='utf-8', errors='replace') as f:
            tail = f.read().splitlines()[-5:]
        if tail:
            print('\n'.join(tail))
    except OSError:
        pass
    return 0


def main(argv):
    arg = argv[1] if len(argv) > 1 else ''
    if arg in ('-h', '--help'):
        print(__doc__.strip())
        return 0
    if sys.platform != 'darwin':
        sys.exit('macos/call.py is for macOS; on Linux use ./call.sh, on Windows windows/call.cmd')
    load_env()
    if arg == 'hangup':
        return hangup()
    if arg == 'restore':
        print('restored' if restore() else 'nothing to restore')
        return 0
    if arg == '--check':
        return check()
    if arg == '--list-devices':
        return list_devices()
    if arg and not arg.isdigit():
        sys.exit(f'unknown argument {arg!r}, see --help')
    return place_call(int(arg) if arg else find_claude())


if __name__ == '__main__':
    sys.exit(main(sys.argv))
