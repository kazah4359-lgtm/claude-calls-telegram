#!/usr/bin/env python3
"""Windows: type a line into the console of a running Claude Code session and press Enter.

  python -I windows/type_into.py [--wait-idle SECONDS] <PID> "/voice call"

The Windows counterpart of ../type_into.py. Instead of the claude.sh wrapper it attaches to the
console of the Claude Code process (AttachConsole) and writes key events into its
input buffer (WriteConsoleInputW), as if they were typed on the keyboard. This works
for Windows Terminal, PowerShell and cmd windows, needs no administrator rights and
no system setting, and only works for processes of the same user.

Guards, the same as on Linux:
  * if Claude Code keeps a session file (~/.claude/sessions/<PID>.json), the PID must have one;
  * --wait-idle: wait until that session is not busy. A line typed while Claude is
    in the middle of a turn only gets queued, and a line typed into a permission
    prompt would answer it, so we never type while a prompt is waiting.

Run it as a separate process (windows/call.py does): while attached, this process
shares Claude's console, so it prints nothing until it has detached again.
"""
import json
import os
import sys
import time

if sys.platform != 'win32':
    sys.exit('windows/type_into.py is for Windows; on Linux use type_into.py')

import ctypes  # noqa: E402
from ctypes import wintypes  # noqa: E402

KEY_EVENT = 0x0001
VK_RETURN = 0x0D
GENERIC_READ, GENERIC_WRITE = 0x80000000, 0x40000000
FILE_SHARE_READ, FILE_SHARE_WRITE = 0x1, 0x2
OPEN_EXISTING = 3
INVALID_HANDLE_VALUE = wintypes.HANDLE(-1).value


# Fixed-width types, so the layout is Windows' (INPUT_RECORD = 20 bytes) on any Python
class KEY_EVENT_RECORD(ctypes.Structure):
    _fields_ = [('bKeyDown', ctypes.c_int32),           # BOOL
                ('wRepeatCount', ctypes.c_uint16),      # WORD
                ('wVirtualKeyCode', ctypes.c_uint16),
                ('wVirtualScanCode', ctypes.c_uint16),
                ('uChar', ctypes.c_uint16),             # WCHAR (UTF-16 code unit)
                ('dwControlKeyState', ctypes.c_uint32)]  # DWORD


class _EVENT(ctypes.Union):
    # INPUT_RECORD.Event is a union; MOUSE_EVENT_RECORD (16 bytes) is its largest member
    _fields_ = [('KeyEvent', KEY_EVENT_RECORD),
                ('_pad', ctypes.c_byte * 16)]


class INPUT_RECORD(ctypes.Structure):
    _fields_ = [('EventType', ctypes.c_uint16),
                ('Event', _EVENT)]


k32 = ctypes.WinDLL('kernel32', use_last_error=True)
k32.AttachConsole.argtypes = [wintypes.DWORD]
k32.AttachConsole.restype = wintypes.BOOL
k32.FreeConsole.restype = wintypes.BOOL
k32.CreateFileW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, wintypes.LPVOID,
                            wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE]
k32.CreateFileW.restype = wintypes.HANDLE
k32.WriteConsoleInputW.argtypes = [wintypes.HANDLE, ctypes.POINTER(INPUT_RECORD),
                                   wintypes.DWORD, ctypes.POINTER(wintypes.DWORD)]
k32.WriteConsoleInputW.restype = wintypes.BOOL
k32.CloseHandle.argtypes = [wintypes.HANDLE]
u32 = ctypes.WinDLL('user32', use_last_error=True)  # VkKeyScanW is not in kernel32
u32.VkKeyScanW.argtypes = [wintypes.WCHAR]
u32.VkKeyScanW.restype = ctypes.c_short


def sessions_dir():
    base = os.environ.get('CLAUDE_CONFIG_DIR') or os.path.join(os.path.expanduser('~'), '.claude')
    return os.path.join(base, 'sessions')


def status(path):
    try:
        with open(path, encoding='utf-8') as f:
            return json.load(f).get('status')
    except (OSError, ValueError):
        return None


def key(ch, vk, down):
    r = INPUT_RECORD()
    r.EventType = KEY_EVENT
    e = r.Event.KeyEvent
    e.bKeyDown = down
    e.wRepeatCount = 1
    e.wVirtualKeyCode = vk
    e.uChar = ord(ch)
    return r


def records(text):
    out = []
    for ch in text:
        if ord(ch) > 0xFFFF:
            raise ValueError(f'cannot type {ch!r}: outside the Basic Multilingual Plane')
        vk = u32.VkKeyScanW(ch)
        vk = 0 if vk == -1 else vk & 0xFF
        out += [key(ch, vk, True), key(ch, vk, False)]
    return out


def write(handle, recs):
    arr = (INPUT_RECORD * len(recs))(*recs)
    n = wintypes.DWORD()
    if not k32.WriteConsoleInputW(handle, arr, len(recs), ctypes.byref(n)):
        raise ctypes.WinError(ctypes.get_last_error())


def type_into(pid, text):
    k32.FreeConsole()  # a process can be attached to one console at a time
    if not k32.AttachConsole(pid):
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        h = k32.CreateFileW('CONIN$', GENERIC_READ | GENERIC_WRITE,
                            FILE_SHARE_READ | FILE_SHARE_WRITE, None, OPEN_EXISTING, 0, None)
        if h == INVALID_HANDLE_VALUE:
            raise ctypes.WinError(ctypes.get_last_error())
        try:
            write(h, records(text))
            time.sleep(0.4)  # let the text land before Enter, as on Linux
            write(h, [key('\r', VK_RETURN, True), key('\r', VK_RETURN, False)])
        finally:
            k32.CloseHandle(h)
    finally:
        k32.FreeConsole()


def main(argv):
    wait = 0.0
    if len(argv) > 1 and argv[1] == '--wait-idle':
        wait = float(argv[2])
        argv = argv[:1] + argv[3:]
    if len(argv) != 3 or not argv[1].isdigit():
        sys.exit(__doc__.strip())
    pid, text = int(argv[1]), argv[2]

    sdir = sessions_dir()
    sfile = os.path.join(sdir, f'{pid}.json')
    if os.path.isdir(sdir) and not os.path.exists(sfile):
        sys.exit(f'pid {pid}: not a Claude Code session ({sfile} missing)')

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
        type_into(pid, text)
    except OSError as e:
        say(f'pid {pid}: could not type into its console: {e}')
        sys.exit(1)
    say(f'typed {text!r} into pid {pid}')


def say(msg):
    # Run by hand from a console, our own console is gone after FreeConsole and
    # printing fails; run by windows/call.py, stdout is a pipe and this works.
    try:
        print(msg, flush=True)
    except (OSError, ValueError):
        pass


if __name__ == '__main__':
    main(sys.argv)
