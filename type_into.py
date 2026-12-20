#!/usr/bin/env python3
"""Type a line into the terminal of a running Claude Code session and press Enter.

  sudo python3 -I type_into.py [--wait-idle SECONDS] <PID> "/voice call"

Uses the TIOCSTI ioctl, which injects bytes into a terminal's input queue.
That needs root (CAP_SYS_ADMIN) for a terminal that is not your own controlling
terminal and, on Linux >= 6.2, `sysctl dev.tty.legacy_tiocsti=1`. See README, Security.

Guards:
  * the terminal must belong to the user who ran sudo (SUDO_UID), never to root or others;
  * if Claude Code keeps a session file (~/.claude/sessions/<PID>.json), the PID must have one;
  * --wait-idle: wait until that session is not busy. A line typed while Claude is
    in the middle of a turn only gets queued, and a line typed into a permission
    prompt would answer it, so we never type while a prompt is waiting.
"""
import fcntl
import json
import os
import pwd
import sys
import termios
import time


def session_file(pid):
    uid = int(os.environ.get('SUDO_UID', os.getuid()))
    home = pwd.getpwuid(uid).pw_dir
    d = os.path.join(home, '.claude', 'sessions')
    return uid, d, os.path.join(d, f'{pid}.json')


def status(path):
    try:
        with open(path) as f:
            return json.load(f).get('status')
    except (OSError, ValueError):
        return None


def main(argv):
    wait = 0.0
    if len(argv) > 1 and argv[1] == '--wait-idle':
        wait = float(argv[2])
        argv = argv[:1] + argv[3:]
    if len(argv) != 3 or not argv[1].isdigit():
        sys.exit(__doc__.strip())
    pid, text = argv[1], argv[2]

    uid, sdir, sfile = session_file(pid)
    if not os.path.exists(f'/proc/{pid}'):
        sys.exit(f'pid {pid}: no such process')
    if os.path.isdir(sdir) and not os.path.exists(sfile):
        sys.exit(f'pid {pid}: not a Claude Code session ({sfile} missing)')
    tty = os.readlink(f'/proc/{pid}/fd/0')
    if not tty.startswith('/dev/pts/'):
        sys.exit(f'pid {pid}: stdin is not a terminal ({tty})')
    if os.stat(tty).st_uid != uid:
        sys.exit(f'{tty} does not belong to uid {uid}, refusing')

    end = time.monotonic() + wait
    st = status(sfile)
    while st in ('busy', 'waiting') and time.monotonic() < end:
        time.sleep(0.5)
        st = status(sfile)
    if st == 'waiting':
        sys.exit(f'pid {pid}: Claude is waiting on a prompt, not typing {text!r}')
    if st == 'busy':
        print(f'pid {pid}: Claude is still busy, {text!r} will wait in its queue', file=sys.stderr)

    fd = os.open(tty, os.O_RDWR | os.O_NOCTTY)
    try:
        for b in text.encode():
            fcntl.ioctl(fd, termios.TIOCSTI, bytes([b]))
        time.sleep(0.4)
        fcntl.ioctl(fd, termios.TIOCSTI, b'\r')
    finally:
        os.close(fd)
    print(f'typed {text!r} into pid {pid} ({tty})')


if __name__ == '__main__':
    main(sys.argv)
