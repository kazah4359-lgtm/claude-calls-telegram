#!/usr/bin/env python3
"""Run Claude Code inside a small terminal wrapper, so call.sh can type into it (Linux, macOS).

  ./claude.sh [claude arguments...]

Start Claude Code through this wrapper (or `alias claude=/path/to/claude.sh` in ~/.bashrc
or ~/.zshrc) and everything works as usual: same terminal, same keys, same window size.
The only difference: the wrapper also listens on a private pipe
~/.claude-calls/<wrapper pid>.fifo, and whatever is written there arrives in Claude Code
as if it was typed on the keyboard. type_into.py writes `/voice call` there.

Why: typing into another program's terminal otherwise needs root. On Linux that is
TIOCSTI through sudo plus `sysctl dev.tty.legacy_tiocsti=1`, which weakens the whole
machine; on macOS it is root (TIOCSTI) or Accessibility permission plus a window in focus.
The wrapper owns Claude's terminal, so it needs none of that, and it works in any
terminal: GNOME Terminal, Konsole, kitty, Alacritty, tmux, the terminal of VS Code or
Cursor, and on a Mac Terminal, iTerm2, Ghostty, Warp.

The pipe and its folder are readable and writable by your user only. Anything that
runs as your user can type into your Claude sessions through it, see README, Security.

Env:
  CLAUDE_BIN        the real `claude` program (default: `claude` from PATH)
  CLAUDE_CALLS_DIR  folder of the pipes (default ~/.claude-calls)
"""
import errno
import fcntl
import os
import pty
import select
import shutil
import signal
import stat
import sys
import termios
import tty

HERE = os.path.dirname(os.path.abspath(__file__))


def pipes_dir():
    return os.environ.get('CLAUDE_CALLS_DIR') or os.path.join(os.path.expanduser('~'), '.claude-calls')


def private_dir(path):
    """Create the folder 0700, and refuse one that is not ours or is open to others."""
    os.makedirs(path, mode=0o700, exist_ok=True)
    st = os.lstat(path)
    if not stat.S_ISDIR(st.st_mode) or st.st_uid != os.getuid():
        sys.exit(f'{path} is not a folder of your user, refusing')
    if st.st_mode & 0o077:
        os.chmod(path, 0o700)
    return path


def find_claude():
    """The real claude program, never this wrapper (an alias does not count, a symlink might)."""
    me = {os.path.realpath(os.path.join(HERE, n))
          for n in ('claude.sh', 'claude_pty.py', os.path.join('macos', 'claude.sh'))}
    cand = os.environ.get('CLAUDE_BIN') or shutil.which('claude')
    if cand and os.path.realpath(cand) not in me:
        return cand
    for d in os.environ.get('PATH', '').split(os.pathsep):
        p = os.path.join(d, 'claude')
        if os.access(p, os.X_OK) and os.path.realpath(p) not in me:
            return p
    sys.exit('claude not found: install Claude Code or set CLAUDE_BIN to its path')


def copy_winsize(src_fd, dst_fd):
    try:
        size = fcntl.ioctl(src_fd, termios.TIOCGWINSZ, b'\0' * 8)
        fcntl.ioctl(dst_fd, termios.TIOCSWINSZ, size)
    except OSError:
        pass


def write_all(fd, data):
    while data:
        try:
            n = os.write(fd, data)
        except OSError as e:
            if e.errno in (errno.EAGAIN, errno.EINTR):
                select.select([], [fd], [], 1)
                continue
            raise
        data = data[n:]


def session_leader(claude, args):
    """Run Claude in its own process group under this small session leader, like a shell.

    If Claude led the session itself, its process group would be "orphaned" and the
    kernel would drop the SIGTSTP it sends itself on Ctrl+Z. Here Ctrl+Z works: Claude
    stops, we stop (SIGSTOP), the wrapper gives the terminal back to your shell, and
    on `fg` everything continues.
    """
    signal.signal(signal.SIGTTOU, signal.SIG_IGN)
    child = os.fork()
    if child == 0:
        os.setpgid(0, 0)
        os.tcsetpgrp(0, os.getpgrp())
        signal.signal(signal.SIGTTOU, signal.SIG_DFL)
        try:
            os.execvp(claude, args)
        except OSError as e:
            os.write(2, f'cannot start {claude}: {e}\n'.encode())
            os._exit(127)
    try:
        os.setpgid(child, child)
        os.tcsetpgrp(0, child)
    except OSError:  # the child got there first
        pass

    def forward(sig, _frame):
        try:
            os.killpg(child, sig)
        except OSError:
            pass
    for sig in (signal.SIGTERM, signal.SIGHUP, signal.SIGINT):
        signal.signal(sig, forward)
    while True:
        try:
            _, st = os.waitpid(child, os.WUNTRACED)
        except InterruptedError:
            continue
        except ChildProcessError:
            os._exit(1)
        if os.WIFSTOPPED(st):
            os.kill(os.getpid(), signal.SIGSTOP)  # the wrapper sees this and suspends
            try:
                os.tcsetpgrp(0, child)
                os.killpg(child, signal.SIGCONT)
            except OSError:
                pass
            continue
        if os.WIFSIGNALED(st):
            os._exit(128 + os.WTERMSIG(st))
        os._exit(os.WEXITSTATUS(st))


def main(argv):
    if len(argv) > 1 and argv[1] == '--wrapper-help':
        print(__doc__.strip())
        return 0
    claude = find_claude()
    args = [claude] + argv[1:]
    if not (os.isatty(0) and os.isatty(1)):  # nothing to wrap: run claude as is
        os.execvp(claude, args)

    fifo = os.path.join(private_dir(pipes_dir()), f'{os.getpid()}.fifo')
    try:
        os.unlink(fifo)  # left over from a dead wrapper whose pid was reused
    except OSError:
        pass
    os.mkfifo(fifo, 0o600)
    # O_RDWR: we are our own writer too, so the pipe never reports EOF between callers
    ffd = os.open(fifo, os.O_RDWR | os.O_NONBLOCK)

    pid, master = pty.fork()
    if pid == 0:  # child: leads the new terminal's session and runs Claude Code in it
        os.close(ffd)
        session_leader(claude, args)

    stdin, stdout = 0, 1
    saved = termios.tcgetattr(stdin)
    copy_winsize(stdin, master)

    wake_r, wake_w = os.pipe()  # signal handlers only poke the loop
    for fd in (wake_r, wake_w):
        fcntl.fcntl(fd, fcntl.F_SETFL, os.O_NONBLOCK)
    pending = set()

    def poke(sig, _frame):
        pending.add(sig)
        try:
            os.write(wake_w, b'.')
        except OSError:
            pass

    for sig in (signal.SIGWINCH, signal.SIGCHLD, signal.SIGTERM, signal.SIGHUP, signal.SIGINT,
                signal.SIGCONT):
        signal.signal(sig, poke)

    def raw():
        tty.setraw(stdin)

    def restore_tty():
        try:
            termios.tcsetattr(stdin, termios.TCSAFLUSH, saved)
        except termios.error:
            pass

    status = None
    stdin_open = True
    raw()
    try:
        while status is None:
            try:
                watch = [master, ffd, wake_r] + ([stdin] if stdin_open else [])
                r, _, _ = select.select(watch, [], [], 1.0)
            except InterruptedError:
                r = []
            if wake_r in r:
                try:
                    os.read(wake_r, 512)
                except OSError:
                    pass
            sigs, pending = pending, set()
            if signal.SIGWINCH in sigs:
                copy_winsize(stdin, master)
            for s in (signal.SIGTERM, signal.SIGHUP, signal.SIGINT):
                if s in sigs:
                    try:
                        os.kill(pid, s)
                    except OSError:
                        pass

            # Claude stopped itself (Ctrl+Z): give the terminal back and stop too,
            # then continue it when the shell resumes us (fg)
            try:
                wpid, wst = os.waitpid(pid, os.WNOHANG | os.WUNTRACED)
            except ChildProcessError:
                wpid, wst = pid, 0
            if wpid == pid:
                if os.WIFSTOPPED(wst):
                    restore_tty()
                    os.kill(os.getpid(), signal.SIGSTOP)
                    raw()
                    copy_winsize(stdin, master)
                    os.kill(pid, signal.SIGCONT)  # the session leader continues Claude
                else:
                    status = wst
                    # drain what Claude printed last
                    while True:
                        try:
                            if not select.select([master], [], [], 0.05)[0]:
                                break
                            data = os.read(master, 65536)
                        except OSError:
                            break
                        if not data:
                            break
                        write_all(stdout, data)
                    break

            if master in r:
                try:
                    data = os.read(master, 65536)
                except OSError:  # EIO: Claude closed its terminal
                    data = b''
                if data:
                    write_all(stdout, data)
                else:
                    _, status = os.waitpid(pid, 0)
                    break
            if stdin_open and stdin in r:
                try:
                    data = os.read(stdin, 65536)
                except OSError:
                    data = b''
                if data:
                    write_all(master, data)
                else:  # our terminal is gone; SIGHUP tells Claude
                    stdin_open = False
            if ffd in r:
                try:
                    data = os.read(ffd, 65536)
                except BlockingIOError:
                    data = b''
                if data:
                    write_all(master, data)
    finally:
        restore_tty()
        os.close(ffd)
        try:
            os.unlink(fifo)
        except OSError:
            pass

    if status is None:
        return 1
    if os.WIFSIGNALED(status):
        return 128 + os.WTERMSIG(status)
    return os.WEXITSTATUS(status)  # Claude's own exit code, passed on by the session leader


if __name__ == '__main__':
    sys.exit(main(sys.argv))
