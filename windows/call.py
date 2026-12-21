#!/usr/bin/env python3
"""Windows: Claude Code calls you on Telegram and talks with its own voice (/voice call).

  python -I windows/call.py [CLAUDE_PID]   place the call; run it in the BACKGROUND and end Claude's turn
  python -I windows/call.py hangup         hang up politely (leave_call)
  python -I windows/call.py restore        put your normal speakers and microphone back
  python -I windows/call.py --check        offline self-check: env, session, devices
  python -I windows/call.py --list-devices print the audio devices
  python -I windows/call.py --help

(windows/call.sh does the same from Git Bash, the shell Claude Code uses on Windows.)

CLAUDE_PID: pid of the Claude Code process whose voice goes on the call. If omitted,
the script walks up its own parents until it finds ~/.claude/sessions/<pid>.json,
i.e. the Claude Code session that started it.

The Windows counterpart of call.sh. Windows has no null sinks, so two virtual audio
cables do their job (VB-Audio VB-CABLE and VB-CABLE A, see README, Windows):

  Claude speaks  -> WIN_PLAYBACK  "CABLE Input"    -> MOUTH_DEVICE "CABLE Output"   -> Telegram mic
  Telegram plays -> EAR_DEVICE    "CABLE-A Input"  -> WIN_RECORDING "CABLE-A Output" -> Claude's mic

Flow: make WIN_PLAYBACK / WIN_RECORDING the Windows default devices (Claude Code uses
the defaults), ring CALL_TO, type `/voice call` into Claude's console when the person
picks up, type `/voice hangup` when the call ends, then restore your default devices.
No administrator rights and no system settings are needed.
"""
import json
import os
import subprocess
import sys
import time
import warnings

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)
from call import hangup_file, load_env  # noqa: E402

STATE = os.path.join(ROOT, '.win_audio_state.json')
CREATE_NO_WINDOW = 0x08000000
DEFAULT_PLAYBACK = 'CABLE Input'
DEFAULT_RECORDING = 'CABLE-A Output'


def now():
    return time.strftime('%H:%M:%S')


def log(msg, err=False):
    print(f'{now()} {msg}', file=sys.stderr if err else sys.stdout, flush=True)


# ---------------------------------------------------------------- audio devices

def audio():
    """pycaw pieces, imported lazily so --help works anywhere."""
    warnings.filterwarnings('ignore', module='pycaw')
    from pycaw.constants import DEVICE_STATE, EDataFlow, ERole
    from pycaw.utils import AudioUtilities
    return AudioUtilities, EDataFlow, ERole, DEVICE_STATE


def endpoints(flow):
    AU, EDataFlow, _, DEVICE_STATE = audio()
    f = EDataFlow.eRender if flow == 'render' else EDataFlow.eCapture
    return [(d.id, d.FriendlyName or '')
            for d in AU.GetAllDevices(f.value, DEVICE_STATE.ACTIVE.value)]


def find_endpoint(flow, name):
    """Same matching as call.py: exact name, then "name (...)", then prefix."""
    devs = endpoints(flow)
    want = name.casefold()
    for test in (lambda t: t == want,
                 lambda t: t.startswith(want + ' ('),
                 lambda t: t.startswith(want)):
        hits = [d for d in devs if test(d[1].casefold())]
        if len(hits) == 1:
            return hits[0]
        if hits:
            names = ', '.join(repr(h[1]) for h in hits)
            sys.exit(f'{name!r} matches several {flow} devices: {names}; set the full name')
    return None


def current_defaults():
    AU, EDataFlow, ERole, _ = audio()
    enum = AU.GetDeviceEnumerator()
    out = {}
    for flow, f in (('render', EDataFlow.eRender), ('capture', EDataFlow.eCapture)):
        for role in (ERole.eConsole, ERole.eMultimedia, ERole.eCommunications):
            try:
                out[f'{flow}:{role.name}'] = enum.GetDefaultAudioEndpoint(f.value, role.value).GetId()
            except Exception:  # no default device of that kind
                pass
    return out


def set_default(dev_id, roles=None):
    AU, _, ERole, _ = audio()
    roles = roles or [ERole.eConsole, ERole.eMultimedia, ERole.eCommunications]
    AU.SetDefaultDevice(dev_id, roles=roles)


def restore():
    """Put back the defaults saved in STATE. Safe to run more than once."""
    if not os.path.exists(STATE):
        return False
    _, _, ERole, _ = audio()
    with open(STATE, encoding='utf-8') as f:
        saved = json.load(f)
    for k, dev_id in saved.items():
        role = getattr(ERole, k.split(':', 1)[1])
        try:
            set_default(dev_id, [role])
        except Exception as e:
            log(f'could not restore {k}: {e}', err=True)
    os.unlink(STATE)
    return True


def switch_to_cables(playback, recording):
    if os.path.exists(STATE):  # left over from a call that was killed
        restore()
    with open(STATE, 'w', encoding='utf-8') as f:
        json.dump(current_defaults(), f)
    set_default(playback[0])
    set_default(recording[0])


# ---------------------------------------------------------------- Claude Code session

def sessions_dir():
    base = os.environ.get('CLAUDE_CONFIG_DIR') or os.path.join(os.path.expanduser('~'), '.claude')
    return os.path.join(base, 'sessions')


def find_claude():
    import psutil
    sdir = sessions_dir()
    try:
        for p in psutil.Process().parents():
            if os.path.exists(os.path.join(sdir, f'{p.pid}.json')):
                return p.pid
    except psutil.Error:
        pass
    return None


def type_into(pid, text):
    r = subprocess.run(
        [sys.executable, '-I', os.path.join(HERE, 'type_into.py'),
         '--wait-idle', os.environ.get('TYPE_WAIT', '20'), str(pid), text],
        capture_output=True, text=True, encoding='utf-8', errors='replace',
        creationflags=CREATE_NO_WINDOW)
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
    import psutil
    try:
        with open(pidfile()) as f:
            pid = int(f.read().strip())
    except (OSError, ValueError):
        return None
    return pid if psutil.pid_exists(pid) else None


def hangup():
    pid = running_call()
    if not pid:
        print('no call in progress')
        return 1
    open(hangup_file(), 'w').close()  # call.py sees it and does leave_call
    print('hanging up')
    import psutil
    try:
        psutil.Process(pid).wait(timeout=10)
    except psutil.TimeoutExpired:  # still ringing: nothing to leave, just stop it
        psutil.Process(pid).terminate()
    except psutil.Error:
        pass
    return 0


def devices():
    playback = os.environ.get('WIN_PLAYBACK') or DEFAULT_PLAYBACK
    recording = os.environ.get('WIN_RECORDING') or DEFAULT_RECORDING
    return playback, recording


def list_devices():
    playback, recording = devices()
    print(f'Windows playback devices (WIN_PLAYBACK, now {playback!r}):')
    for _, n in endpoints('render'):
        print(f'  {n!r}')
    print(f'Windows recording devices (WIN_RECORDING, now {recording!r}):')
    for _, n in endpoints('capture'):
        print(f'  {n!r}')
    print()
    sys.stdout.flush()
    return subprocess.call([sys.executable, '-I', os.path.join(ROOT, 'call.py'), '--list-devices'])


def check():
    playback, recording = devices()
    ok = True
    for flow, name, var in (('render', playback, 'WIN_PLAYBACK'),
                            ('capture', recording, 'WIN_RECORDING')):
        found = find_endpoint(flow, name)
        print(f'{var:13} {repr(found[1]) if found else f"{name!r} NOT FOUND"}')
        ok &= bool(found)
    sys.stdout.flush()
    rc = subprocess.call([sys.executable, '-I', os.path.join(ROOT, 'call.py'), '--check'])
    return 0 if ok and rc == 0 else 1


def place_call(claude_pid):
    if not claude_pid:
        sys.exit('usage: windows/call.py [CLAUDE_PID] (could not find the Claude Code session pid)')
    import psutil
    if not psutil.pid_exists(claude_pid):
        sys.exit(f'no process {claude_pid}')
    if running_call():
        sys.exit('a call is already in progress')

    playback_name, recording_name = devices()
    playback = find_endpoint('render', playback_name)
    recording = find_endpoint('capture', recording_name)
    if not (playback and recording):
        missing = playback_name if not playback else recording_name
        sys.exit(f'audio device {missing!r} not found: install the virtual cables '
                 '(README, Windows) or set WIN_PLAYBACK/WIN_RECORDING, see --list-devices')

    hook('BEFORE_CALL')
    answered = False
    try:
        # Claude Code uses the default devices: it speaks into the cable that Telegram
        # records from, and listens to the cable that Telegram plays into
        switch_to_cables(playback, recording)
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
                proc.wait()

        # The Telegram call is over, but Claude's voice mode is not: it would keep
        # talking to whatever the default devices become. Stop it before switching back.
        if answered:
            if not type_into(claude_pid, '/voice hangup'):
                log('could not type /voice hangup, do it by hand in the Claude session', err=True)
            time.sleep(1)
    finally:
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
    if sys.platform != 'win32':
        sys.exit('windows/call.py is for Windows; on Linux use ./call.sh')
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
