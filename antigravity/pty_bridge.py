#!/usr/bin/env python3
"""Spawn `agy` inside a PTY (no sudo / no TIOCSTI needed!) and bridge it with `call.py`.

Features:
- Uses fast model + low effort (AGY_MODEL / AGY_EFFORT) without touching global agy defaults.
- Optional custom agent (AGY_AGENT) and a short priming turn before `/voice live` so both
  the Gemini Live voice frontend and the backend agent know they are on a Telegram voice call.
- Applies `/voice speaker`, `/voice speed`, and `/voice duplex` from `.env` while ringing.
- Watches `.ctl/*.cmd` so the agent itself (via `./ctl.sh`) can switch voice, speed, volume,
  or duplex LIVE mid-call without `sudo` or `TIOCSTI` (works inside sandbox).
- Seamlessly bounces `/voice stop` -> `/voice live` on speaker change without dropping Telegram.
- Auto-hangs up Telegram (`SIGINT` to `call.py` -> polite `leave_call`) when Gemini Live
  stops voice chat (e.g. user says goodbye / hang up).

Usage:
  pty_bridge.py [--dry-run] [-- agy_args...]
"""
import fcntl
import glob
import os
import pty
import re
import select
import shutil
import signal
import struct
import subprocess
import sys
import termios
import threading
import time

HERE = os.path.dirname(os.path.abspath(__file__))
PARENT = os.path.dirname(HERE)
CTL_DIR = os.path.join(HERE, '.ctl')
CTL_SH = os.path.join(HERE, 'ctl.sh')

AGY_BIN = os.environ.get('AGY_BIN') or shutil.which('agy') or os.path.expanduser('~/.local/bin/agy')
PY_BIN = os.environ.get('PY') or (
    os.path.join(HERE, '.venv', 'bin', 'python')
    if os.path.exists(os.path.join(HERE, '.venv', 'bin', 'python'))
    else os.path.join(PARENT, '.venv', 'bin', 'python')
)
AGY_CWD = os.path.expanduser(os.environ.get('AGY_CWD', '~'))

AGY_MODEL = os.environ.get('AGY_MODEL', 'gemini-helium').strip()
AGY_EFFORT = os.environ.get('AGY_EFFORT', 'low').strip()
AGY_AGENT = os.environ.get('AGY_AGENT', 'tg-call').strip()

VOICE_START_CMD = os.environ.get('VOICE_START_CMD', '/voice live')
VOICE_STOP_CMD = os.environ.get('VOICE_STOP_CMD', '/voice stop')
VOICE_SPEAKER = os.environ.get('VOICE_SPEAKER', '').strip()
VOICE_SPEED = os.environ.get('VOICE_SPEED', '').strip()
VOICE_DUPLEX = os.environ.get('VOICE_DUPLEX', '').strip()
VOICE_PRIME = os.environ.get('VOICE_PRIME', '1') == '1'
MENDEL_WAIT = float(os.environ.get('AGY_MENDEL_WAIT', '4.5'))

DEFAULT_PRIME_PROMPT = (
    f'[Call context] A live Telegram voice call is starting via {HERE}. '
    'The user is on a regular Telegram phone call: they do NOT have the Antigravity GUI, '
    'terminal window, or any settings gear icon in front of them — never mention app UI settings or a gear icon. '
    'Keep spoken replies concise (1-2 sentences), natural, and fast, with no markdown. '
    f'You CAN change your own voice, speed, volume, or duplex mid-call ONLY by running {CTL_SH} '
    '(e.g. speaker Finn, speed 1.25, duplex on; male voices: Arlo, Finn, Gero, Olin; '
    'female voices: Fola, Lora, Cleo, Tari, Neno). Never pretend you changed the voice without running the command. '
    'When the user asks to hang up or says goodbye, say bye briefly and end voice chat. '
    'Reply with exactly one word: READY_ON_LINE.'
)
PRIME_PROMPT = os.environ.get('VOICE_PRIME_PROMPT', DEFAULT_PRIME_PROMPT)
PRIME_MARKER = os.environ.get('VOICE_PRIME_MARKER', 'ready_on_line').strip().lower()

ALLOWED_CTL_PREFIXES = (
    '/voice speaker ',
    '/voice speed ',
    '/voice volume ',
    '/voice duplex ',
    '/voice mute',
    '/voice stop',
    '/voice live',
)

ANSI_RE = re.compile(r'\x1b\[[0-9;?]*[a-zA-Z]|\x1b\][^\x07]*\x07|\x1b[()][AB012]|\r')
PTY_LOCK = threading.Lock()


def strip_ansi(raw: bytes) -> str:
    return ANSI_RE.sub('', raw.decode('utf-8', errors='replace'))


def set_winsize(fd, rows=40, cols=120):
    fcntl.ioctl(fd, termios.TIOCSWINSZ, struct.pack('HHHH', rows, cols, 0, 0))


def send_cmd(master_fd, text, enter_delay=0.35):
    with PTY_LOCK:
        os.write(master_fd, text.encode('utf-8'))
        time.sleep(enter_delay)
        os.write(master_fd, b'\r')


def has_flag(args, *flags):
    for a in args:
        for f in flags:
            if a == f or a.startswith(f + '='):
                return True
    return False


def agent_exists(name: str) -> bool:
    if not name:
        return False
    roots = [
        os.path.join(AGY_CWD, '.agents', 'agents'),
        os.path.expanduser('~/.gemini/config/agents'),
    ]
    for root in roots:
        if os.path.exists(os.path.join(root, f'{name}.md')) or os.path.exists(
            os.path.join(root, name, 'agent.md')
        ):
            return True
    return False


def build_agy_args(user_args):
    args = list(user_args)
    resuming = has_flag(args, '-c', '--continue', '-r', '--resume', '--conversation')

    prefix = []
    if not has_flag(args, '--no-server', '--server'):
        prefix.append('--no-server')
    if AGY_MODEL and not has_flag(args, '--model'):
        prefix.extend(['--model', AGY_MODEL])
    if AGY_EFFORT and not has_flag(args, '--effort'):
        prefix.extend(['--effort', AGY_EFFORT])
    if AGY_AGENT and not resuming and not has_flag(args, '--agent') and agent_exists(AGY_AGENT):
        prefix.extend(['--agent', AGY_AGENT])

    return prefix + args, resuming


def clear_ctl_dir():
    os.makedirs(CTL_DIR, exist_ok=True)
    for path in glob.glob(os.path.join(CTL_DIR, '*.cmd')):
        try:
            os.unlink(path)
        except OSError:
            pass


def start_ctl_watcher(master_fd, state):
    clear_ctl_dir()

    def _watch():
        while not state['stop_drain'].is_set() and not state['shutting_down'].is_set():
            for path in sorted(glob.glob(os.path.join(CTL_DIR, '*.cmd'))):
                try:
                    with open(path, encoding='utf-8') as f:
                        cmd = f.read().strip()
                except OSError:
                    continue
                try:
                    os.unlink(path)
                except OSError:
                    pass
                if not cmd:
                    continue
                if not any(cmd == p or cmd.startswith(p) for p in ALLOWED_CTL_PREFIXES):
                    print(f'{time.strftime("%H:%M:%S")} ctl rejected: {cmd!r}', flush=True)
                    continue
                print(f'{time.strftime("%H:%M:%S")} ctl inject: {cmd!r}', flush=True)
                try:
                    if cmd.startswith('/voice speaker ') and state['voice_active'].is_set():
                        # Gemini Live applies a new voice when live mode starts:
                        # bounce /voice stop -> /voice live seamlessly without dropping Telegram.
                        state['restarting_voice'].set()
                        try:
                            send_cmd(master_fd, cmd)
                            time.sleep(0.4)
                            send_cmd(master_fd, VOICE_STOP_CMD)
                            time.sleep(1.0)
                            state['voice_active'].clear()
                            send_cmd(master_fd, VOICE_START_CMD)
                            deadline = time.monotonic() + 6.0
                            while time.monotonic() < deadline and not state['voice_active'].is_set():
                                time.sleep(0.1)
                        finally:
                            state['restarting_voice'].clear()
                    else:
                        send_cmd(master_fd, cmd)
                except OSError:
                    break
            time.sleep(0.1)

    t = threading.Thread(target=_watch, daemon=True)
    t.start()
    return t


def spawn_agy(agy_args, log_path, on_voice_stopped):
    master_fd, slave_fd = pty.openpty()
    set_winsize(slave_fd, 40, 120)

    env = os.environ.copy()
    env.setdefault('TERM', 'xterm-256color')
    env['PULSE_SINK'] = 'agy_mouth'
    env['PULSE_SOURCE'] = 'agy_ear.monitor'

    proc = subprocess.Popen(
        [AGY_BIN, *agy_args],
        cwd=AGY_CWD,
        stdin=slave_fd,
        stdout=slave_fd,
        stderr=slave_fd,
        env=env,
        start_new_session=True,
        close_fds=True,
    )
    os.close(slave_fd)

    state = {
        'stop_drain': threading.Event(),
        'ready': threading.Event(),
        'prime_sent': threading.Event(),
        'primed': threading.Event(),
        'voice_active': threading.Event(),
        'restarting_voice': threading.Event(),
        'shutting_down': threading.Event(),
    }
    log_f = open(log_path, 'wb')

    def _drain():
        buf = ''
        prime_buf = ''
        saw_prime_working = False
        while not state['stop_drain'].is_set():
            try:
                r, _, _ = select.select([master_fd], [], [], 0.2)
                if not r:
                    continue
                chunk = os.read(master_fd, 4096)
                if not chunk:
                    break
                log_f.write(chunk)
                log_f.flush()

                text = strip_ansi(chunk)
                buf = (buf + text)[-16384:]

                if not state['ready'].is_set() and 'for shortcuts' in buf:
                    state['ready'].set()

                if state['prime_sent'].is_set() and not state['primed'].is_set():
                    prime_buf = (prime_buf + text)[-16384:]
                    low = prime_buf.lower()
                    if 'esc to cancel' in low or 'thought for' in low:
                        saw_prime_working = True
                    if (PRIME_MARKER and low.count(PRIME_MARKER) >= 2) or (
                        saw_prime_working and 'for shortcuts' in text
                    ):
                        state['primed'].set()

                last_start = max(buf.rfind('Started voice chat'), buf.rfind('● Live '))
                last_stop = buf.rfind('Stopped voice chat')

                if last_start > last_stop:
                    state['voice_active'].set()
                elif (
                    last_stop > last_start
                    and 'Stopped voice chat' in text
                    and state['voice_active'].is_set()
                    and not state['shutting_down'].is_set()
                ):
                    state['voice_active'].clear()
                    if not state['restarting_voice'].is_set():
                        on_voice_stopped()
            except OSError:
                break
        try:
            log_f.close()
        except OSError:
            pass

    t = threading.Thread(target=_drain, daemon=True)
    t.start()
    return proc, master_fd, state, t


def apply_voice_settings(master_fd):
    if VOICE_SPEAKER:
        send_cmd(master_fd, f'/voice speaker {VOICE_SPEAKER}')
        time.sleep(0.5)
    if VOICE_SPEED:
        send_cmd(master_fd, f'/voice speed {VOICE_SPEED}')
        time.sleep(0.5)
    if VOICE_DUPLEX in ('0', '1'):
        val = 'on' if VOICE_DUPLEX == '1' else 'off'
        send_cmd(master_fd, f'/voice duplex {val}')
        time.sleep(0.5)


def shutdown_agy(proc, master_fd, state):
    state['shutting_down'].set()
    clear_ctl_dir()
    if proc.poll() is None:
        if state['voice_active'].is_set():
            try:
                send_cmd(master_fd, VOICE_STOP_CMD)
                time.sleep(1.2)
            except OSError:
                pass
        try:
            send_cmd(master_fd, '/exit')
        except OSError:
            pass
        try:
            proc.wait(timeout=3.0)
        except subprocess.TimeoutExpired:
            try:
                os.killpg(proc.pid, signal.SIGTERM)
                proc.wait(timeout=2.0)
            except Exception:
                try:
                    os.killpg(proc.pid, signal.SIGKILL)
                except Exception:
                    pass
    state['stop_drain'].set()
    try:
        os.close(master_fd)
    except OSError:
        pass


def main():
    args = sys.argv[1:]
    dry_run = False
    if args and args[0] == '--dry-run':
        dry_run = True
        args = args[1:]
    if args and args[0] == '--':
        args = args[1:]

    agy_args, resuming = build_agy_args(args)
    log_path = os.path.join(HERE, 'agy.log')
    print(f'{time.strftime("%H:%M:%S")} starting agy {" ".join(agy_args)} (log: {log_path})', flush=True)

    call_proc_holder = {'proc': None}

    def _on_voice_stopped():
        print(f'{time.strftime("%H:%M:%S")} voice chat stopped by agy -> hanging up Telegram call', flush=True)
        cp = call_proc_holder['proc']
        if cp is not None and cp.poll() is None:
            try:
                cp.send_signal(signal.SIGINT)
            except OSError:
                pass

    agy_proc, master_fd, state, _ = spawn_agy(agy_args, log_path, _on_voice_stopped)

    ready = state['ready'].wait(timeout=20.0)
    ready_at = time.monotonic()
    print(f'{time.strftime("%H:%M:%S")} agy ready={ready}', flush=True)
    time.sleep(1.2)

    if agy_proc.poll() is not None:
        print(f'{time.strftime("%H:%M:%S")} agy exited early (code {agy_proc.returncode}), check {log_path}', file=sys.stderr)
        state['stop_drain'].set()
        return 1

    start_ctl_watcher(master_fd, state)
    should_prime = VOICE_PRIME and not resuming and not has_flag(args, '-i', '--prompt-interactive')

    if dry_run:
        try:
            if should_prime:
                print(f'{time.strftime("%H:%M:%S")} dry-run: sending priming turn', flush=True)
                state['prime_sent'].set()
                send_cmd(master_fd, PRIME_PROMPT, enter_delay=0.25)
                primed = state['primed'].wait(timeout=15.0)
                print(f'{time.strftime("%H:%M:%S")} dry-run: primed={primed}', flush=True)
                time.sleep(0.8)
            remain = MENDEL_WAIT - (time.monotonic() - ready_at)
            if remain > 0:
                time.sleep(remain)
            print(f'{time.strftime("%H:%M:%S")} dry-run: applying voice settings & starting {VOICE_START_CMD!r}', flush=True)
            apply_voice_settings(master_fd)
            send_cmd(master_fd, VOICE_START_CMD)
            time.sleep(3.0)
            ctl_test = os.environ.get('DRY_RUN_CTL_TEST', '').strip()
            if ctl_test:
                print(f'{time.strftime("%H:%M:%S")} dry-run: testing ctl.sh {ctl_test}', flush=True)
                subprocess.run([CTL_SH, '--once', *ctl_test.split()], check=False)
                time.sleep(2.5)
            time.sleep(3.0)
            print(f'{time.strftime("%H:%M:%S")} dry-run: voice_active={state["voice_active"].is_set()}, stopping', flush=True)
        finally:
            shutdown_agy(agy_proc, master_fd, state)
        return 0

    err_path = os.path.join(HERE, 'call.err')
    err_f = open(err_path, 'wb')
    call_proc = subprocess.Popen(
        [PY_BIN, '-I', os.path.join(HERE, 'call.py')],
        stdout=subprocess.PIPE,
        stderr=err_f,
        text=True,
        bufsize=1,
    )
    call_proc_holder['proc'] = call_proc

    # Run priming + voice settings in parallel while Telegram is ringing so pickup has minimal silence
    prep_done = threading.Event()
    cancel_prep = threading.Event()

    def _prepare_while_ringing():
        try:
            if should_prime and not cancel_prep.is_set():
                print(f'{time.strftime("%H:%M:%S")} priming agy while ringing', flush=True)
                state['prime_sent'].set()
                send_cmd(master_fd, PRIME_PROMPT, enter_delay=0.25)
                primed = state['primed'].wait(timeout=10.0)
                print(f'{time.strftime("%H:%M:%S")} primed={primed}', flush=True)
                if not cancel_prep.is_set():
                    time.sleep(0.5)
            remain = MENDEL_WAIT - (time.monotonic() - ready_at)
            if remain > 0 and not cancel_prep.is_set():
                cancel_prep.wait(timeout=remain)
            if not cancel_prep.is_set():
                apply_voice_settings(master_fd)
        except OSError:
            pass
        finally:
            prep_done.set()

    prep_thread = threading.Thread(target=_prepare_while_ringing, daemon=True)
    prep_thread.start()

    def _forward_sig(signum, _frame):
        if call_proc.poll() is None:
            call_proc.send_signal(signal.SIGINT)

    signal.signal(signal.SIGINT, _forward_sig)
    signal.signal(signal.SIGTERM, _forward_sig)

    try:
        assert call_proc.stdout is not None
        for line in call_proc.stdout:
            line = line.strip()
            if not line:
                continue
            print(f'{time.strftime("%H:%M:%S")} {line}', flush=True)
            parts = line.split(None, 1)
            ev = parts[0]
            if ev == 'ANSWERED':
                prep_done.wait(timeout=15.0)
                send_cmd(master_fd, VOICE_START_CMD)
                print(f'{time.strftime("%H:%M:%S")} sent {VOICE_START_CMD!r} to agy', flush=True)
        call_rc = call_proc.wait()
    finally:
        cancel_prep.set()
        prep_done.wait(timeout=2.0)
        err_f.close()
        shutdown_agy(agy_proc, master_fd, state)

    print(f'{time.strftime("%H:%M:%S")} call finished (rc={call_rc})', flush=True)
    if os.path.getsize(err_path) > 0:
        with open(err_path, encoding='utf-8', errors='replace') as f:
            tail = f.readlines()[-5:]
        if tail:
            print('--- call.err ---', flush=True)
            print(''.join(tail).rstrip(), flush=True)
    return call_rc


if __name__ == '__main__':
    sys.exit(main())
