#!/usr/bin/env python3
"""Type a line into a running Claude Code session and press Enter (Linux, macOS).

  python3 -I type_into.py [--wait-idle SECONDS] <PID> "/voice call"
  python3 -I type_into.py --find <PID>     print the pipe it would use, type nothing

Needs no sudo, no TIOCSTI and no system setting, but Claude Code has to run inside the
wrapper claude.sh: the wrapper owns Claude's terminal and passes whatever arrives on its
pipe ~/.claude-calls/<wrapper pid>.fifo to Claude as keyboard input. This script finds
that pipe among the parents of PID. (Windows has its own windows/type_into.py.)

Guards:
  * only a pipe that belongs to your user is used (the wrapper makes it 0600 in a 0700 folder);
  * if Claude Code keeps a session file (~/.claude/sessions/<PID>.json), the PID must have one;
  * --wait-idle: wait until that session is not busy. A line typed while Claude is
    in the middle of a turn only gets queued, and a line typed into a permission
    prompt would answer it, so we never type while a prompt is waiting.
"""
import errno
import json
import os
import stat
import subprocess
import sys
import time


def sessions_dir():
    base = os.environ.get('CLAUDE_CONFIG_DIR') or os.path.join(os.path.expanduser('~'), '.claude')
    return os.path.join(base, 'sessions')


def pipes_dir():
    return os.environ.get('CLAUDE_CALLS_DIR') or os.path.join(os.path.expanduser('~'), '.claude-calls')


def parent(pid):
    """Parent pid: from /proc on Linux, via ps(1) on macOS (which has no /proc)."""
    try:
        with open(f'/proc/{pid}/stat', 'rb') as f:
            # the name in (...) may contain spaces and ')', so split after the last ')'
            return int(f.read().rsplit(b')', 1)[1].split()[1])
    except (OSError, ValueError, IndexError):
        pass
    try:
        out = subprocess.run(['ps', '-o', 'ppid=', '-p', str(pid)],
                             capture_output=True, text=True).stdout.strip()
        return int(out) if out else 0
    except (OSError, ValueError):
        return 0


def ancestors(pid):
    """pid, its parent, grandparent... up to (not including) launchd/init."""
    seen = []
    while pid > 1 and pid not in seen:
        seen.append(pid)
        pid = parent(pid)
    return seen


def alive(pid):
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def find_pipe(pid):
    """The pipe of the claude.sh wrapper that runs PID, or None."""
    d = pipes_dir()
    for p in ancestors(pid):
        path = os.path.join(d, f'{p}.fifo')
        try:
            st = os.lstat(path)
        except OSError:
            continue
        if stat.S_ISFIFO(st.st_mode) and st.st_uid == os.getuid():
            return path
    return None


def status(path):
    try:
        with open(path, encoding='utf-8') as f:
            return json.load(f).get('status')
    except (OSError, ValueError):
        return None


def send(pipe, data):
    # O_NONBLOCK: a pipe whose wrapper is gone fails at once (ENXIO) instead of hanging
    fd = os.open(pipe, os.O_WRONLY | os.O_NONBLOCK)
    try:
        os.write(fd, data)  # short lines are written in one piece (PIPE_BUF)
    finally:
        os.close(fd)


def type_into(pipe, text):
    send(pipe, text.encode())
    time.sleep(0.4)  # let the text land before Enter, as on Linux
    send(pipe, b'\r')


NO_WRAPPER = ('Claude Code was not started through claude.sh, so there is no way to type '
              'into it. Quit it and start it with /path/to/claude-calls-telegram/claude.sh, '
              'or add `alias claude=/path/to/claude-calls-telegram/claude.sh` to ~/.bashrc '
              '(~/.zshrc on a Mac) and open a new terminal, see README.')


def main(argv):
    if len(argv) == 3 and argv[1] == '--find' and argv[2].isdigit():
        pipe = find_pipe(int(argv[2]))
        print(pipe or 'no pipe: ' + NO_WRAPPER)
        return 0 if pipe else 1
    wait = 0.0
    if len(argv) > 1 and argv[1] == '--wait-idle':
        wait = float(argv[2])
        argv = argv[:1] + argv[3:]
    if len(argv) != 3 or not argv[1].isdigit():
        sys.exit(__doc__.strip())
    pid, text = int(argv[1]), argv[2]

    if not alive(pid):
        sys.exit(f'pid {pid}: no such process')
    sdir = sessions_dir()
    sfile = os.path.join(sdir, f'{pid}.json')
    if os.path.isdir(sdir) and not os.path.exists(sfile):
        sys.exit(f'pid {pid}: not a Claude Code session ({sfile} missing)')
    pipe = find_pipe(pid)
    if not pipe:
        sys.exit(f'pid {pid}: {NO_WRAPPER}')

    end = time.monotonic() + wait
    st = status(sfile)
    while st in ('busy', 'waiting') and time.monotonic() < end:
        time.sleep(0.5)
        st = status(sfile)
    if st == 'waiting':
        sys.exit(f'pid {pid}: Claude is waiting on a prompt, not typing {text!r}')
    if st == 'busy':
        print(f'pid {pid}: Claude is still busy, {text!r} will wait in its queue', file=sys.stderr)

    try:
        type_into(pipe, text)
    except OSError as e:
        if e.errno == errno.ENXIO:
            sys.exit(f'pid {pid}: the claude.sh wrapper of {pipe} is gone')
        sys.exit(f'pid {pid}: could not type: {e}')
    print(f'typed {text!r} into pid {pid}')
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv))
