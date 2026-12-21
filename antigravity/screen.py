"""A small terminal screen in memory: feed it what a TUI prints, read back what is on the screen.

pty_bridge.py needs to know what agy shows right now ("speaking", "Stopped voice chat"...).
The raw output does not tell: a TUI rewrites only the characters that changed ("thinking" ->
"speaking" arrives as "spea"), moves the cursor instead of printing spaces, and prints old lines
again when it repaints. So the output is applied to a rows x cols grid, as a terminal does.
Colours are ignored. No dependencies.
"""
import codecs
import re
import unicodedata

CSI_RE = re.compile(r'\x1b\[([0-9:;<=>?]*)[ -/]*([@-~])')
STRING_RE = re.compile(r'\x1b[\]PX^_].*?(?:\x07|\x1b\\)', re.S)  # OSC, DCS, SOS, PM, APC
MAX_PENDING = 65536


class Screen:
    def __init__(self, rows=40, cols=120):
        self.rows, self.cols = rows, cols
        self._decode = codecs.getincrementaldecoder('utf-8')('replace').decode
        self._pending = ''
        self.reset()

    def reset(self):
        self.grid = [self._blank() for _ in range(self.rows)]
        self.x = self.y = 0
        self.top, self.bot = 0, self.rows - 1
        self.saved = (0, 0)
        self.main = None  # the normal screen while the alternate one is shown
        self.last = ' '

    def _blank(self):
        return [' '] * self.cols

    def lines(self):
        return [''.join(row).rstrip() for row in self.grid]

    def feed(self, data: bytes):
        text = self._pending + self._decode(data)
        self._pending = ''
        i, n = 0, len(text)
        while i < n:
            ch = text[i]
            if ch != '\x1b':
                self._char(ch)
                i += 1
                continue
            m = CSI_RE.match(text, i)
            if m:
                self._csi(m.group(1), m.group(2))
                i = m.end()
                continue
            nxt = text[i + 1:i + 2]
            if nxt and nxt in ']PX^_':
                m = STRING_RE.match(text, i)
                if m:
                    i = m.end()
                    continue
            elif nxt and nxt in '()*+#% ':
                if i + 2 < n:
                    i += 3
                    continue
            elif nxt and nxt != '[':
                self._esc(nxt)
                i += 2
                continue
            # an escape sequence cut in two by the read: keep it for the next chunk
            if n - i < MAX_PENDING:
                self._pending = text[i:]
            return

    def _char(self, ch):
        if ch == '\r':
            self.x = 0
        elif ch in '\n\x0b\x0c':
            self._index()
        elif ch == '\b':
            self.x = max(0, min(self.x, self.cols - 1) - 1)
        elif ch == '\t':
            self.x = min(self.cols - 1, (self.x // 8 + 1) * 8)
        elif ch >= ' ' and ch != '\x7f' and not unicodedata.combining(ch):
            wide = unicodedata.east_asian_width(ch) in 'WF'
            if self.x + wide >= self.cols:  # wrap only when the next character comes
                self.x = 0
                self._index()
            self.grid[self.y][self.x] = self.last = ch
            self.x += 1
            if wide:
                self.grid[self.y][self.x] = ''
                self.x += 1

    def _index(self):
        if self.y == self.bot:
            self._scroll(1)
        elif self.y < self.rows - 1:
            self.y += 1

    def _scroll(self, n, top=None):
        """Scroll the region (from `top`) up by n lines, down if n < 0."""
        top = self.top if top is None else top
        size = self.bot - top + 1
        n = max(-size, min(size, n))
        part = self.grid[top:self.bot + 1]
        new = [self._blank() for _ in range(abs(n))]
        self.grid[top:self.bot + 1] = part[n:] + new if n > 0 else new + part[:size + n]

    def _esc(self, c):
        if c == '7':
            self.saved = (self.x, self.y)
        elif c == '8':
            self.x, self.y = self.saved
        elif c == 'D':
            self._index()
        elif c == 'E':
            self.x = 0
            self._index()
        elif c == 'M':
            if self.y == self.top:
                self._scroll(-1)
            else:
                self.y = max(0, self.y - 1)
        elif c == 'c':
            self.reset()

    def _csi(self, params, c):
        if params[:1] in ('?', '<', '=', '>'):
            if params in ('?1049', '?47', '?1047') and c in 'hl':
                self._alt(c == 'h')
            return
        p = [int(v) if v.isdigit() else 0 for v in params.split(';')]
        n = max(1, p[0])
        x, y = min(self.x, self.cols - 1), self.y
        row = self.grid[y]
        if c == 'A':
            y -= n
        elif c in 'Be':
            y += n
        elif c in 'Ca':
            x += n
        elif c == 'D':
            x -= n
        elif c == 'E':
            x, y = 0, y + n
        elif c == 'F':
            x, y = 0, y - n
        elif c in 'G`':
            x = n - 1
        elif c == 'd':
            y = n - 1
        elif c in 'Hf':
            y, x = n - 1, (max(1, p[1]) if len(p) > 1 else 1) - 1
        elif c == 'I':
            x = (x // 8 + n) * 8
        elif c == 'Z':
            x = max(0, (x + 7) // 8 - n) * 8
        elif c == 'J':
            self._erase_line(p[0])
            if p[0] == 0:
                self.grid[y + 1:] = [self._blank() for _ in range(self.rows - y - 1)]
            elif p[0] == 1:
                self.grid[:y] = [self._blank() for _ in range(y)]
            elif p[0] == 2:
                self.grid = [self._blank() for _ in range(self.rows)]
            return
        elif c == 'K':
            self._erase_line(p[0])
            return
        elif c == 'X':
            row[x:x + n] = [' '] * len(row[x:x + n])
            return
        elif c == 'P':
            del row[x:x + n]
            row += [' '] * (self.cols - len(row))
            return
        elif c == '@':
            row[x:x] = [' '] * n
            del row[self.cols:]
            return
        elif c == 'b':
            for _ in range(min(n, self.cols)):
                self._char(self.last)
            return
        elif c in 'ST':
            self._scroll(n if c == 'S' else -n)
            return
        elif c in 'LM':
            if self.top <= y <= self.bot:
                self._scroll(n if c == 'M' else -n, top=y)
                self.x = 0
            return
        elif c == 'r':
            top, bot = n - 1, (p[1] if len(p) > 1 and p[1] else self.rows) - 1
            if top < bot < self.rows:
                self.top, self.bot = top, bot
                x = y = 0
        elif c == 's':
            self.saved = (self.x, self.y)
            return
        elif c == 'u':
            x, y = self.saved
        else:
            return
        self.x = max(0, min(self.cols - 1, x))
        self.y = max(0, min(self.rows - 1, y))

    def _erase_line(self, mode):
        row, x = self.grid[self.y], min(self.x, self.cols - 1)
        a, b = {0: (x, self.cols), 1: (0, x + 1), 2: (0, self.cols)}.get(mode, (0, 0))
        row[a:b] = [' '] * (b - a)

    def _alt(self, on):
        if on and self.main is None:
            self.main = (self.grid, self.x, self.y)
            self.grid = [self._blank() for _ in range(self.rows)]
        elif not on and self.main is not None:
            self.grid, self.x, self.y = self.main
            self.main = None
        self.top, self.bot = 0, self.rows - 1
