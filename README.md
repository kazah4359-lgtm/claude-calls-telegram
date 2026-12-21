# claude-calls-telegram

<p>
  <a href="https://t.me/abuz_ai"><img alt="Telegram @abuz_ai" src="https://img.shields.io/badge/Telegram-@abuz__ai-26A5E4?style=for-the-badge&logo=telegram&logoColor=white"></a>
  <a href="https://www.youtube.com/@tropoklad"><img alt="YouTube @tropoklad" src="https://img.shields.io/badge/YouTube-@tropoklad-FF0000?style=for-the-badge&logo=youtube&logoColor=white"></a>
  <img alt="License MIT" src="https://img.shields.io/badge/license-MIT-green?style=for-the-badge">
</p>

Claude Code or Google Antigravity CLI (`agy` / Gemini Live) calls you on Telegram. Your phone rings
with an ordinary Telegram call, you pick up, and the voice on the line is your live agent session,
with all its context and tools.

[English](#english) · [Windows (EN)](#windows) · [macOS (EN)](#macos) · [Google Antigravity / Gemini Live (EN)](#google-antigravity-cli-gemini-live) · [Русский](#русский) · [Windows (RU)](#windows-1) · [macOS (RU)](#macos-1) · [Google Antigravity / Gemini Live (RU)](#google-antigravity-cli-gemini-live-1)

---

## English

### What it is

- `call.py` places a private (P2P) Telegram call from a **user account** with
  [Telethon](https://github.com/LonamiWebs/Telethon) and
  [py-tgcalls](https://github.com/pytgcalls/pytgcalls).
- Audio goes through two virtual PipeWire/PulseAudio null sinks:
  - `claude_ear`: the caller's voice is played here, its monitor is Claude's microphone;
  - `claude_mouth`: Claude speaks here, its monitor is what the other side hears.
- `call.sh` creates the sinks, makes them the default devices, rings, and when the person picks up
  types `/voice call` into the Claude Code session (`type_into.py`). Claude Code is started through
  the small wrapper [`claude.sh`](claude.sh), which lets the script type into it without sudo.
  When the call ends it types `/voice hangup`, unloads the sinks and restores your audio devices.

**Demo.** You give Claude a long job and say "call me when it's done". Twenty minutes later your
phone rings in Telegram. You pick up: "The migration finished, two tables had conflicts, want me to
walk you through them?" You talk it over, give the next instruction, say bye, Claude hangs up and
keeps working.

### Requirements

- Linux with PipeWire (`pipewire-pulse`) or PulseAudio, and `pactl`. For a Mac see [macOS](#macos),
  for Windows see [Windows](#windows).
- Python 3.10+.
- Claude Code with voice mode that supports `/voice call` and `/voice hangup`.
- Your own `api_id` / `api_hash` from <https://my.telegram.org> (API development tools).
- A Telegram **user** account to call from (a second account or your own). A bot will not work:
  bots cannot make private calls.
- Claude Code started through [`claude.sh`](claude.sh) (an alias does it for you, see
  [Install](#install)). No sudo and no system settings are needed.

### Install

```bash
git clone https://github.com/kazah4359-lgtm/claude-calls-telegram
cd claude-calls-telegram
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
cp .env.example .env && chmod 600 .env   # then fill it in, see below
.venv/bin/python login.py                # first Telethon login: phone, code, 2FA password
```

`login.py` creates `caller.session` (or whatever `TG_SESSION` says). It is a full login to the
account: keep it private, it is already in `.gitignore`.

Start Claude Code through the wrapper, so `call.sh` can type `/voice call` into it. The easiest
way is an alias, then open a new terminal and start `claude` as usual:

```bash
echo "alias claude='$PWD/claude.sh'" >> ~/.bashrc   # zsh: ~/.zshrc
```

The wrapper runs the real `claude` in its own terminal and passes everything through: same keys,
same window size, Ctrl+Z works, the exit code is Claude's. It works in any terminal (GNOME
Terminal, Konsole, kitty, Alacritty, tmux, the terminal of VS Code or Cursor). Sessions that were
already running before the alias cannot be called into: restart them. Without an alias, start
`/path/to/claude-calls-telegram/claude.sh` instead of `claude`.

Coming from the old version with sudo? See [Upgrading from the sudo version](#upgrading-from-the-sudo-version).

### `.env`

| Variable | Meaning |
|---|---|
| `TG_API_ID`, `TG_API_HASH` | your app credentials from my.telegram.org |
| `TG_SESSION` | Telethon session of the calling account, default `./caller` |
| `CALL_TO` | who to call: numeric user id or `@username` |
| `RING` | seconds to ring, default 45 |
| `MAXLEN` | max call length in seconds, default 1800 |
| `TYPE_WAIT` | seconds to wait for Claude to finish its turn before typing, default 20 |
| `BEFORE_CALL`, `AFTER_CALL` | optional shell hooks, e.g. stop and restart another script that uses the same session |
| `PY` | Python of the venv, default `.venv/bin/python` |

Check the setup without calling anyone (run from a Claude Code session, it also checks the
wrapper):

```bash
./call.sh --check
```

### Run

From inside a Claude Code session (that is what the skill does):

```bash
./call.sh            # in the background; the session pid is found automatically
./call.sh hangup     # hang up politely
```

From another terminal, pass the pid of the `claude` process: `./call.sh <CLAUDE_PID>`
(the one that has `~/.claude/sessions/<pid>.json`).

Output, one event per line: `CALLING`, `ANSWERED`, `ENDED <reason>`, `call finished`.
`ENDED no-answer` means nobody picked up. Errors of `call.py` go to `call.err`.

### Use it as a skill

Copy [`examples/SKILL.md`](examples/SKILL.md) to `~/.claude/skills/call-me/SKILL.md`, replace
`/path/to/claude-calls-telegram` with the real path, and tell Claude "call me when you're done".
The skill tells Claude to start `call.sh` in the background and **end its turn immediately**.

### Limitations and gotchas

- **Call only after Claude's turn ends.** `/voice call` is typed into the terminal; while Claude
  is still working it only waits in the queue and the person hears silence. `type_into.py` waits
  up to `TYPE_WAIT` seconds for the session to become idle, then queues anyway.
- **Voice mode does not stop when the Telegram call ends.** It would keep talking through your
  speakers and listening to your microphone. `call.sh` types `/voice hangup` after every answered
  call; if that fails, run it by hand.
- **Unload, don't just switch back.** While the sinks exist, WirePlumber may keep your microphone on
  `claude_ear.monitor` even after the default source is restored. `call.sh` unloads the modules on
  exit. If it was killed with `-9`, run
  `pactl list short modules | grep claude_` and `pactl unload-module <id>`.
- During the call the virtual sinks are your default devices: any other sound your machine plays
  goes into the call.
- One Telethon session cannot be used by two running processes. If another script uses the same
  account, stop it in `BEFORE_CALL` and start it again in `AFTER_CALL`, or create a second session
  with `login.py` and a different `TG_SESSION`.
- A numeric `CALL_TO` must be resolvable: the person should be in the account's contacts or recent
  chats. `@username` always works. The callee's privacy settings ("Who can call me") can block calls.
- The voice assistant in the call does not see instructions you wrote as text before the call
  (language, role, topics to avoid). It may also claim it "cannot make calls"; it is on one.
- A second `/voice call` during a live call answers "Already on a call", that is harmless.
- **A session started without `claude.sh` cannot be called into.** `call.sh` finds that out before
  the phone rings and says so. Claude Code inside an IDE panel (not a terminal) cannot be wrapped.
- `call.sh` needs Linux (PipeWire/PulseAudio); on a Mac it hands over to [`macos/`](#macos).
  On Windows use [`windows/`](#windows).

### Security

- **How typing works.** The wrapper `claude.sh` keeps a pipe `~/.claude-calls/<pid>.fifo` (the
  folder is `0700`, the pipe `0600`: your user only); what is written there arrives in Claude Code
  as keyboard input. No root, no TIOCSTI, no system setting. Anything running as your user,
  including Claude itself, can type into your wrapped Claude sessions through it, which could also
  answer Claude's own permission prompts. That is no more than it can already do to your account
  (for example by editing `~/.bashrc`), and `type_into.py`:
  - only uses a pipe that belongs to your user;
  - only types into processes that are Claude Code sessions (`~/.claude/sessions/<pid>.json`);
  - never types while the session is waiting on a prompt.
- Earlier versions typed with TIOCSTI through sudo and needed `dev.tty.legacy_tiocsti=1`, which
  lets every program on the machine push commands into the terminal that started it. If you set
  that up, undo it: [Upgrading from the sudo version](#upgrading-from-the-sudo-version).
- **The voice on the call is your Claude Code session** with all its access: files, shell, tools,
  secrets it can read. Whoever is on the line can ask it to do things. Call only yourself or people
  you fully trust with that session.
- **Do not call strangers.** Unsolicited automated calls are spam, break Telegram's Terms of Service
  and will get the account limited or banned. `CALL_TO` is meant to be you.
- Keep `.env` and `*.session` private: the session file is a full login to the Telegram account.

### Upgrading from the sudo version

Earlier versions typed into Claude's terminal with TIOCSTI through sudo. Nothing of that is used
any more. If you followed the old install steps, undo them (this is the last time sudo is needed):

```bash
cd /path/to/claude-calls-telegram && git pull

# 1. turn TIOCSTI back off (on kernels older than 6.2 the setting does not exist, skip it)
sudo rm -f /etc/sysctl.d/90-tiocsti.conf
sudo sysctl dev.tty.legacy_tiocsti=0

# 2. remove the passwordless sudo rule and the root-owned copy of the old script
sudo rm -f /etc/sudoers.d/claude-type-into /usr/local/libexec/claude-type-into.py

# 3. start Claude Code through the wrapper from now on
echo "alias claude='$PWD/claude.sh'" >> ~/.bashrc   # zsh: ~/.zshrc
```

Then delete the `TYPE_INTO=` line from `.env` (`call.sh` ignores it and reminds you), open a new
terminal and restart your Claude Code sessions with `claude`. Check with `./call.sh --check` from
a Claude Code session. The skill (`examples/SKILL.md`) does not change.

### Windows

Experimental. The same call, without PipeWire, `sudo` or TIOCSTI: [`windows/call.py`](windows/call.py)
switches the Windows default devices to two virtual audio cables for the length of the call and
types `/voice call` into Claude Code's console window with `WriteConsoleInput`
([`windows/type_into.py`](windows/type_into.py)). No administrator rights are needed.

```
Claude speaks  -> CABLE Input    -> CABLE Output   -> microphone of the Telegram call
Telegram plays -> CABLE-A Input  -> CABLE-A Output -> Claude's microphone
```

1. Install two virtual cables from VB-Audio (<https://vb-audio.com/Cable/>): **VB-CABLE** and
   **VB-CABLE A+B**, and reboot. Any other pair of cables works too, set their names in `.env`
   (`WIN_PLAYBACK`, `MOUTH_DEVICE`, `EAR_DEVICE`, `WIN_RECORDING`, see `.env.example`).
2. Install, in PowerShell or cmd (Python 3.10+ from python.org):
   ```
   git clone https://github.com/kazah4359-lgtm/claude-calls-telegram
   cd claude-calls-telegram
   py -m venv .venv
   .venv\Scripts\pip install -r requirements.txt
   copy .env.example .env
   .venv\Scripts\python login.py
   ```
   Fill in `.env` before `login.py`, the same way as on Linux.
3. Check, without calling anyone: `windows\call.cmd --check`. If a device is not found,
   `windows\call.cmd --list-devices` prints the names to put in `.env`.
4. Call from a Claude Code session (Claude Code runs commands in Git Bash on Windows):
   `windows/call.sh` in the background, `windows/call.sh hangup` to hang up. In the skill
   ([`examples/SKILL.md`](examples/SKILL.md)) use these two commands instead of `call.sh`.

Gotchas on Windows:

- Claude Code must run in a console window (Windows Terminal, PowerShell or cmd), not inside an
  IDE's terminal tab, where there is no console to type into.
- During the call the cables are your default devices, so other sounds of the PC go into the call.
  If the script was killed and your speakers or microphone are still the cables, run
  `windows\call.cmd restore`.
- The Security notes above still hold, except that no wrapper is needed: anything running as your
  Windows user can type into your own console windows anyway.

### macOS

Experimental. The same call, without PipeWire, `sudo` or TIOCSTI. On a Mac `./call.sh` hands over
to [`macos/call.py`](macos/call.py), so the commands and the skill stay the same. For the length of
the call it makes two BlackHole devices your default output and input, and types `/voice call` into
Claude Code through the same small terminal wrapper as on Linux, [`claude.sh`](claude.sh). No sudo,
no Accessibility permission and no system settings are needed.

```
Claude speaks  -> BlackHole 2ch (output)  -> BlackHole 2ch (input)  -> microphone of the Telegram call
Telegram plays -> BlackHole 16ch (output) -> BlackHole 16ch (input) -> Claude's microphone
```

Requirements: a Mac with Apple silicon (M1 or newer) and macOS 14 Sonoma or newer, because the
call library (ntgcalls) ships ready builds only for those; Python 3.10+; [Homebrew](https://brew.sh).

1. Install the two audio devices and the tool that switches them, then reboot (or log out and in):
   ```bash
   brew install blackhole-2ch blackhole-16ch switchaudio-osx python@3.12
   ```
   Homebrew asks for your Mac password to install the audio drivers. Any other pair of loopback
   devices works too, set their names in `.env` (`MAC_PLAYBACK`,
   `MOUTH_DEVICE`, `EAR_DEVICE`, `MAC_RECORDING`, see `.env.example`).
2. Install, in Terminal:
   ```bash
   git clone https://github.com/kazah4359-lgtm/claude-calls-telegram
   cd claude-calls-telegram
   python3.12 -m venv .venv
   .venv/bin/pip install -r requirements.txt
   cp .env.example .env && chmod 600 .env   # fill it in, the same way as on Linux
   .venv/bin/python login.py
   ```
3. Start Claude Code through the wrapper. The easiest way is an alias in `~/.zshrc`, then open a
   new terminal window and start `claude` as usual:
   ```bash
   echo "alias claude='$PWD/claude.sh'" >> ~/.zshrc
   ```
   The wrapper runs the real `claude` in its own terminal and passes everything through, so
   nothing changes for you. It works in Terminal, iTerm2, Ghostty, Warp and the terminal of
   VS Code or Cursor. A session started without it cannot be called into. An older alias to
   `macos/claude.sh` keeps working.
4. Check, without calling anyone: `macos/call.sh --check` (from a Claude Code session it also checks
   the wrapper). If a device is not found, `macos/call.sh --list-devices` prints the names to put in
   `.env`.
5. Call from a Claude Code session: `./call.sh` in the background, `./call.sh hangup` to hang up,
   exactly as on Linux. The skill [`examples/SKILL.md`](examples/SKILL.md) works unchanged.

Gotchas on macOS:

- The first call may show "Terminal would like to access the microphone" (or iTerm2, VS Code...).
  Allow it: both Claude's voice mode and the Telegram call listen through that app. If you said no
  earlier, turn it on in System Settings, Privacy & Security, Microphone.
- During the call the BlackHole devices are your default output and input, so other sounds of the
  Mac (music, videos) go into the call. Alert sounds stay on your speakers. If the script was killed
  and your speakers or microphone are still BlackHole, run `macos/call.sh restore`.
- Intel Macs and macOS 13 or older: there is no ready build of ntgcalls, `pip install` will try to
  compile it and most likely fail.
- Typing works the same way as on Linux, through the wrapper's pipe, see [Security](#security).
- The Antigravity (`agy`) part is still Linux only.

### Google Antigravity CLI (Gemini Live)

The [`antigravity/`](antigravity/) directory adds standalone support for **Google Antigravity CLI (`agy` `/voice live`, powered by Gemini Live)** without touching the Claude Code setup:

- **No `sudo`, no `TIOCSTI`**: [`antigravity/pty_bridge.py`](antigravity/pty_bridge.py) spawns `agy` inside its own PTY and bridges audio via `agy_ear` / `agy_mouth` null sinks.
- **Fast replies**: launches `agy` with `--model gemini-helium --effort low` by default (does not overwrite your global `agy` settings).
- **Call-aware priming + custom agent**: runs a short priming turn while the phone is ringing so Gemini Live knows it is on a Telegram call (and won't tell you to click a "gear icon"). Copy [`antigravity/examples/agent.md`](antigravity/examples/agent.md) to `~/.gemini/config/agents/tg-call/agent.md` and [`antigravity/examples/SKILL.md`](antigravity/examples/SKILL.md) to `~/.gemini/config/skills/agy-call/SKILL.md`.
- **Live mid-call voice switching**: switch among the 9 Gemini Live voices (`Arlo`, `Finn`, `Gero`, `Olin`, `Fola`, `Lora`, `Cleo`, `Tari`, `Neno`), playback speed, volume, or full-duplex barge-in during the call, see [Changing the voice during a call](#changing-the-voice-during-a-call).
- **Auto-hangup**: when voice chat ends (`Stopped voice chat`), does not come back after a voice change, or `agy` itself exits, the bridge hangs up politely instead of leaving you on a silent line.

Requirements: `agy` 1.6.0 or newer (the bridge starts it with `--no-server`). Run `agy` once by hand in
`AGY_CWD` (your home folder by default), sign in and answer the folder trust question: while such a
question is on its screen, the bridge does not call.

Quick start (reuses the repo's `.venv`, `.env`, and `caller.session`):

```bash
cp antigravity/.env.example antigravity/.env   # optional overrides (voice, speed, model, prompt)
./antigravity/call.sh --check                  # verify credentials, session, audio
./antigravity/call.sh --dry-run                # test agy /voice live without dialing
./antigravity/call.sh                          # place a Telegram voice call
./antigravity/ctl.sh speaker Finn              # switch voice live mid-call
./antigravity/call.sh hangup                   # hang up politely
```

#### Changing the voice during a call

Gemini Live picks its voice when a live session starts and cannot change it inside a running
session (the Live API takes the voice only in the session setup). So a new voice needs a new live
session. `pty_bridge.py` does this for you: it types `/voice speaker <Name>`, then `/voice stop` and
`/voice live`. The `agy` conversation stays the same, so the new voice remembers what you talked
about, and the Telegram call stays up. You hear about 1-2 s of silence, then the new voice; it may
wait for you to say something first.

Three ways to ask for it, all go through the same queue:

1. **Telegram message (works always).** While the call is on, send the calling account an ordinary
   text message from the phone you are talking on: a voice name (`Finn`, or in Cyrillic `Финн`),
   `male` / `female` (next voice of that kind), `speed 1.3`, `volume 80`, or `voices` for the list.
   It answers in the chat. This does not depend on Gemini understanding you. Only the private chat
   with `CALL_TO` counts, not groups. Turn it off with `TG_CONTROL=0`.
2. **By voice.** Ask Gemini "switch to Lora". It runs `ctl.sh speaker Lora`; this needs the
   `tg-call` agent from `examples/agent.md` (it lets commands run without asking), with the real
   path to `ctl.sh` in it. When you resume a conversation (`-r`) the agent and the priming turn are
   skipped, so asking by voice may not work there; use a message.
3. **From a terminal:** `./antigravity/ctl.sh speaker Finn`.

The restart waits until the agent has finished its turn and Gemini has stopped speaking (no
`esc to cancel`, `speaking` or `thinking` in the status rows of agy's screen for
`VOICE_SWITCH_QUIET` seconds, at most `VOICE_SWITCH_MAX_WAIT`), so it does not cut the reply off.
A stop that the bridge makes itself does not hang up the Telegram call. If your `agy` already
applies `/voice speaker` without a restart, set `VOICE_SWITCH_RESTART=0`. If the voice does not
change, look at the bridge output in the terminal and at `antigravity/agy.log`.

### License

MIT, see [LICENSE](LICENSE).

---

## Русский

### Что это

Claude Code звонит вам в Telegram. Телефон звонит обычным звонком Telegram, вы берёте трубку, и в
трубке голосовой режим Claude Code (`/voice call`) той самой сессии, которая вам позвонила, со всем
её контекстом и инструментами.

- `call.py` делает личный (P2P) звонок Telegram с **пользовательского аккаунта** через Telethon и
  py-tgcalls.
- Звук идёт через два виртуальных null-sink'а PipeWire/PulseAudio:
  - `claude_ear`: сюда играет голос собеседника, его монитор служит микрофоном Claude;
  - `claude_mouth`: сюда говорит Claude, его монитор слышит собеседник.
- `call.sh` создаёт эти устройства, ставит их по умолчанию и звонит. Когда собеседник берёт трубку,
  скрипт впечатывает `/voice call` в сессию Claude Code (`type_into.py`). Claude Code запускается через
  маленькую обёртку [`claude.sh`](claude.sh), благодаря ей скрипт печатает в него без sudo.
  Когда звонок кончился, впечатывает `/voice hangup`, выгружает устройства и возвращает ваш звук.

**Демо.** Вы даёте Claude долгую задачу и говорите: «позвони, когда закончишь». Через двадцать минут
звонит Telegram. Берёте трубку: «Миграция прошла, в двух таблицах конфликты, рассказать?» Обсуждаете,
даёте следующую задачу, прощаетесь, Claude кладёт трубку и работает дальше.

### Требования

- Linux с PipeWire (`pipewire-pulse`) или PulseAudio и `pactl`. Для Мака см. [macOS](#macos-1),
  для Windows см. [Windows](#windows-1).
- Python 3.10+.
- Claude Code с голосовым режимом, где есть `/voice call` и `/voice hangup`.
- Свои `api_id` / `api_hash` с <https://my.telegram.org> (API development tools).
- **Пользовательский** аккаунт Telegram, с которого звонить (второй или свой). Бот не подойдёт:
  боты не умеют личные звонки.
- Claude Code, запущенный через [`claude.sh`](claude.sh) (псевдоним делает это за вас, см. «Установка»).
  Ни sudo, ни системные настройки не нужны.

### Установка

```bash
git clone https://github.com/kazah4359-lgtm/claude-calls-telegram
cd claude-calls-telegram
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
cp .env.example .env && chmod 600 .env   # заполнить, см. ниже
.venv/bin/python login.py                # первый вход Telethon: номер, код, пароль 2FA
```

`login.py` создаёт `caller.session` (или имя из `TG_SESSION`). Это полноценный вход в аккаунт:
держите файл при себе, он уже в `.gitignore`.

Запускайте Claude Code через обёртку, чтобы `call.sh` мог впечатать в него `/voice call`. Проще
всего сделать псевдоним, открыть новый терминал и запускать `claude` как обычно:

```bash
echo "alias claude='$PWD/claude.sh'" >> ~/.bashrc   # для zsh: ~/.zshrc
```

Обёртка запускает настоящий `claude` в собственном терминале и пропускает всё насквозь: те же
клавиши, тот же размер окна, Ctrl+Z работает, код выхода тот же, что у Claude. Работает в любом
терминале (GNOME Terminal, Konsole, kitty, Alacritty, tmux, терминал VS Code или Cursor). В сессии,
запущенные до псевдонима, позвонить не получится: перезапустите их. Без псевдонима запускайте
`/path/to/claude-calls-telegram/claude.sh` вместо `claude`.

Ставили старую версию с sudo? См. «[Если стояла старая версия с sudo](#если-стояла-старая-версия-с-sudo)».

### `.env`

| Переменная | Что это |
|---|---|
| `TG_API_ID`, `TG_API_HASH` | ключи вашего приложения с my.telegram.org |
| `TG_SESSION` | сессия Telethon звонящего аккаунта, по умолчанию `./caller` |
| `CALL_TO` | кому звонить: числовой id или `@username` |
| `RING` | сколько секунд звонить, по умолчанию 45 |
| `MAXLEN` | потолок разговора в секундах, по умолчанию 1800 |
| `TYPE_WAIT` | сколько секунд ждать конца хода Claude перед печатью, по умолчанию 20 |
| `BEFORE_CALL`, `AFTER_CALL` | необязательные команды до и после звонка, например погасить и снова поднять другой скрипт на той же сессии |
| `PY` | Python из venv, по умолчанию `.venv/bin/python` |

Проверить настройку без звонка (из сессии Claude Code заодно проверит обёртку):

```bash
./call.sh --check
```

### Запуск

Из сессии Claude Code (так делает скилл):

```bash
./call.sh            # фоном; PID сессии скрипт найдёт сам
./call.sh hangup     # положить трубку по-человечески
```

Из другого терминала передайте PID процесса `claude`: `./call.sh <CLAUDE_PID>`
(того, у которого есть `~/.claude/sessions/<pid>.json`).

Вывод, по событию в строке: `CALLING`, `ANSWERED`, `ENDED <причина>`, `call finished`.
`ENDED no-answer` значит, что трубку не взяли. Ошибки `call.py` пишутся в `call.err`.

### Подключить скиллом

Скопируйте [`examples/SKILL.md`](examples/SKILL.md) в `~/.claude/skills/call-me/SKILL.md`, замените
`/path/to/claude-calls-telegram` на настоящий путь и скажите Claude «позвони, когда закончишь».
Скилл велит Claude запустить `call.sh` фоном и **сразу закончить ход**.

### Ограничения и грабли

- **Звонок только после конца хода Claude.** `/voice call` впечатывается в терминал; пока Claude
  работает, команда стоит в очереди, а собеседник слышит тишину. `type_into.py` ждёт до
  `TYPE_WAIT` секунд, пока сессия освободится, потом всё равно ставит команду в очередь.
- **Голосовой режим сам не выключается, когда звонок в Telegram кончился.** Он продолжит говорить
  в колонки и слушать микрофон. `call.sh` после каждого состоявшегося звонка впечатывает
  `/voice hangup`; не вышло, наберите сами.
- **Выгружать, а не просто переключать.** Пока устройства загружены, WirePlumber может держать
  микрофон на `claude_ear.monitor`, даже если умолчание вернули. `call.sh` на выходе выгружает модули.
  Если скрипт убили через `-9`: `pactl list short modules | grep claude_` и
  `pactl unload-module <id>`.
- Во время звонка виртуальные устройства стоят по умолчанию: любой другой звук машины уходит в звонок.
- Одну сессию Telethon не могут держать два запущенных процесса. Если на том же аккаунте работает
  другой скрипт, гасите его в `BEFORE_CALL` и поднимайте в `AFTER_CALL`, или заведите вторую сессию
  через `login.py` с другим `TG_SESSION`.
- Числовой `CALL_TO` должен находиться: человек в контактах аккаунта или в недавних чатах.
  `@username` работает всегда. Настройки приватности собеседника («Кто может мне звонить») могут
  запретить звонок.
- Голосовой помощник в звонке не видит указаний, написанных текстом до звонка (язык, роль,
  запретные темы). Ещё он может сказать «позвонить не могу»: это неправда, он уже в звонке.
- Повторный `/voice call` при живом разговоре отвечает «Already on a call», это не страшно.
- **В сессию, запущенную без `claude.sh`, позвонить нельзя.** `call.sh` выясняет это до гудка и
  пишет, что делать. Claude Code в панели IDE (не в терминале) обернуть не получится.
- `call.sh` рассчитан на Linux (PipeWire/PulseAudio); на Маке он передаёт работу
  [`macos/`](#macos-1). На Windows есть [`windows/`](#windows-1).

### Безопасность

- **Как работает печать.** Обёртка `claude.sh` держит канал `~/.claude-calls/<pid>.fifo` (папка
  `0700`, канал `0600`: только ваш пользователь); что туда записано, приходит в Claude Code как ввод
  с клавиатуры. Ни root, ни TIOCSTI, ни системных настроек. Всё, что работает от вашего пользователя,
  включая самого Claude, может через канал печатать в ваши сессии Claude под обёрткой, а значит и
  отвечать на его же запросы разрешений. Это не больше того, что оно и так может сделать с вашей
  учётной записью (например, поправить `~/.bashrc`), а `type_into.py`:
  - берёт только канал, который принадлежит вашему пользователю;
  - печатает только в процессы, которые являются сессиями Claude Code (`~/.claude/sessions/<pid>.json`);
  - никогда не печатает, пока сессия ждёт ответа на запрос.
- Прежние версии печатали через TIOCSTI с sudo и требовали `dev.tty.legacy_tiocsti=1`, а это
  позволяет любой программе на машине подкладывать команды в терминал, который её запустил. Если
  вы это настраивали, откатите: «[Если стояла старая версия с sudo](#если-стояла-старая-версия-с-sudo)».
- **Голос в трубке и есть ваша сессия Claude Code** со всеми её доступами: файлы, оболочка,
  инструменты, секреты, которые она может прочитать. Кто на линии, тот может попросить её что-то
  сделать. Звоните только себе или людям, которым доверяете эту сессию.
- **Не звоните незнакомым.** Непрошеные автоматические звонки это спам и нарушение условий Telegram,
  аккаунт ограничат или забанят. `CALL_TO` задуман как вы сами.
- Держите `.env` и `*.session` при себе: файл сессии даёт полный вход в аккаунт Telegram.

### Если стояла старая версия с sudo

Прежние версии печатали в терминал Claude через TIOCSTI с sudo. Теперь ничего из этого не нужно.
Если вы ставили по старой инструкции, откатите её (sudo понадобится в последний раз):

```bash
cd /path/to/claude-calls-telegram && git pull

# 1. снова выключить TIOCSTI (на ядрах старше 6.2 такой настройки нет, пропустите)
sudo rm -f /etc/sysctl.d/90-tiocsti.conf
sudo sysctl dev.tty.legacy_tiocsti=0

# 2. убрать правило sudo без пароля и копию старого скрипта, принадлежащую root
sudo rm -f /etc/sudoers.d/claude-type-into /usr/local/libexec/claude-type-into.py

# 3. дальше запускать Claude Code через обёртку
echo "alias claude='$PWD/claude.sh'" >> ~/.bashrc   # для zsh: ~/.zshrc
```

Потом удалите строку `TYPE_INTO=` из `.env` (`call.sh` её не использует и напомнит), откройте новый
терминал и перезапустите сессии Claude Code командой `claude`. Проверка: `./call.sh --check` из
сессии Claude Code. Скилл (`examples/SKILL.md`) менять не нужно.

### Windows

Экспериментально. Тот же звонок, но без PipeWire, `sudo` и TIOCSTI: [`windows/call.py`](windows/call.py)
на время звонка делает два виртуальных аудиокабеля устройствами Windows по умолчанию и впечатывает
`/voice call` в консольное окно Claude Code через `WriteConsoleInput`
([`windows/type_into.py`](windows/type_into.py)). Права администратора не нужны.

```
Claude говорит    -> CABLE Input    -> CABLE Output   -> микрофон звонка Telegram
Telegram играет   -> CABLE-A Input  -> CABLE-A Output -> микрофон Claude
```

1. Поставьте два виртуальных кабеля VB-Audio (<https://vb-audio.com/Cable/>): **VB-CABLE** и
   **VB-CABLE A+B**, и перезагрузитесь. Подойдёт и любая другая пара кабелей, впишите их имена в `.env`
   (`WIN_PLAYBACK`, `MOUTH_DEVICE`, `EAR_DEVICE`, `WIN_RECORDING`, см. `.env.example`).
2. Установка в PowerShell или cmd (Python 3.10+ с python.org):
   ```
   git clone https://github.com/kazah4359-lgtm/claude-calls-telegram
   cd claude-calls-telegram
   py -m venv .venv
   .venv\Scripts\pip install -r requirements.txt
   copy .env.example .env
   .venv\Scripts\python login.py
   ```
   Перед `login.py` заполните `.env`, так же как на Linux.
3. Проверка без звонка: `windows\call.cmd --check`. Если устройство не нашлось,
   `windows\call.cmd --list-devices` покажет имена, которые вписать в `.env`.
4. Звонок из сессии Claude Code (на Windows Claude Code выполняет команды в Git Bash):
   `windows/call.sh` фоном, `windows/call.sh hangup` чтобы положить трубку. В скилле
   ([`examples/SKILL.md`](examples/SKILL.md)) используйте эти две команды вместо `call.sh`.

Грабли на Windows:

- Claude Code должен работать в консольном окне (Windows Terminal, PowerShell или cmd), а не во
  вкладке терминала внутри IDE: там нет консоли, в которую можно печатать.
- Во время звонка кабели стоят устройствами по умолчанию, и любой другой звук компьютера уходит в
  звонок. Если скрипт убили, а колонки или микрофон так и остались кабелями, запустите
  `windows\call.cmd restore`.
- Раздел «Безопасность» выше в силе, только обёртка здесь не нужна: всё, что работает от вашего
  пользователя Windows, и так может печатать в ваши консольные окна.

### macOS

Экспериментально. Тот же звонок, но без PipeWire, `sudo` и TIOCSTI. На Маке `./call.sh` сам передаёт
работу [`macos/call.py`](macos/call.py), поэтому команды и скилл те же. На время звонка скрипт делает
два устройства BlackHole выходом и входом звука по умолчанию и впечатывает `/voice call` в Claude Code
через ту же маленькую обёртку терминала, что и на Linux, [`claude.sh`](claude.sh). Не нужны ни sudo,
ни разрешение «Универсальный доступ», ни системные настройки.

```
Claude говорит    -> BlackHole 2ch (выход)  -> BlackHole 2ch (вход)  -> микрофон звонка Telegram
Telegram играет   -> BlackHole 16ch (выход) -> BlackHole 16ch (вход) -> микрофон Claude
```

Требования: Мак на Apple silicon (M1 и новее) и macOS 14 Sonoma или новее, потому что библиотека
звонков (ntgcalls) выпускает готовые сборки только под них; Python 3.10+; [Homebrew](https://brew.sh).

1. Поставьте два аудиоустройства и программу, которая их переключает, и перезагрузитесь (или выйдите
   из учётной записи и зайдите снова):
   ```bash
   brew install blackhole-2ch blackhole-16ch switchaudio-osx python@3.12
   ```
   Для установки аудиодрайверов Homebrew спросит пароль от Мака. Подойдёт и любая другая пара
   петлевых устройств, впишите их имена в `.env` (`MAC_PLAYBACK`,
   `MOUTH_DEVICE`, `EAR_DEVICE`, `MAC_RECORDING`, см. `.env.example`).
2. Установка в Терминале:
   ```bash
   git clone https://github.com/kazah4359-lgtm/claude-calls-telegram
   cd claude-calls-telegram
   python3.12 -m venv .venv
   .venv/bin/pip install -r requirements.txt
   cp .env.example .env && chmod 600 .env   # заполнить, так же как на Linux
   .venv/bin/python login.py
   ```
3. Запускайте Claude Code через обёртку. Проще всего добавить псевдоним в `~/.zshrc`, открыть новое
   окно терминала и запускать `claude` как обычно:
   ```bash
   echo "alias claude='$PWD/claude.sh'" >> ~/.zshrc
   ```
   Обёртка запускает настоящий `claude` в собственном терминале и пропускает всё насквозь, для вас
   ничего не меняется. Работает в Терминале, iTerm2, Ghostty, Warp и терминале VS Code или Cursor.
   В сессию, запущенную без обёртки, позвонить не получится. Старый псевдоним на `macos/claude.sh`
   тоже работает.
4. Проверка без звонка: `macos/call.sh --check` (из сессии Claude Code заодно проверит обёртку).
   Если устройство не нашлось, `macos/call.sh --list-devices` покажет имена, которые вписать в `.env`.
5. Звонок из сессии Claude Code: `./call.sh` фоном, `./call.sh hangup` чтобы положить трубку, ровно
   как на Linux. Скилл [`examples/SKILL.md`](examples/SKILL.md) работает без изменений.

Грабли на macOS:

- При первом звонке может выскочить «Терминал запрашивает доступ к микрофону» (или iTerm2, VS Code...).
  Разрешите: и голосовой режим Claude, и звонок Telegram слушают через это приложение. Если раньше
  запретили, включите в Системных настройках, «Конфиденциальность и безопасность», «Микрофон».
- Во время звонка BlackHole стоит выходом и входом по умолчанию, и любой другой звук Мака (музыка,
  видео) уходит в звонок. Системные звуки остаются в колонках. Если скрипт убили, а колонки или
  микрофон так и остались BlackHole, запустите `macos/call.sh restore`.
- Маки на Intel и macOS 13 и старше: готовой сборки ntgcalls нет, `pip install` попробует собрать её
  сам и, скорее всего, не сможет.
- Печать работает так же, как на Linux, через канал обёртки, см. «Безопасность».
- Часть для Antigravity (`agy`) пока только для Linux.

### Google Antigravity CLI (Gemini Live)

В папке [`antigravity/`](antigravity/) добавлена полностью независимая поддержка **Google Antigravity CLI (`agy` `/voice live` на базе Gemini Live)** — контур Claude Code не затронут:

- **Без `sudo` и `TIOCSTI`**: [`antigravity/pty_bridge.py`](antigravity/pty_bridge.py) запускает `agy` прямо в собственном PTY и прокидывает звук через отдельные null-sink'и `agy_ear` / `agy_mouth`.
- **Быстрые ответы**: по умолчанию запускает `agy` с `--model gemini-helium --effort low` (глобальный дефолт `agy` не меняется).
- **Контекст звонка и кастомный агент**: пока идёт гудок, делает короткий прайминг, чтобы Gemini Live понимал, что это звонок в Telegram (и не отправлял в «шестерёнку настроек»). Скопируйте [`antigravity/examples/agent.md`](antigravity/examples/agent.md) в `~/.gemini/config/agents/tg-call/agent.md`, а [`antigravity/examples/SKILL.md`](antigravity/examples/SKILL.md) в `~/.gemini/config/skills/agy-call/SKILL.md`.
- **Смена голоса прямо во время разговора**: любой из 9 голосов Gemini Live (`Arlo`, `Finn`, `Gero`, `Olin`, `Fola`, `Lora`, `Cleo`, `Tari`, `Neno`), скорость, громкость и full-duplex меняются во время звонка, см. [Смена голоса во время звонка](#смена-голоса-во-время-звонка).
- **Автосброс**: когда голосовой чат завершился (`Stopped voice chat`), не вернулся после смены голоса или закрылся сам `agy`, мост вежливо кладёт трубку, чтобы вы не сидели в тишине.

Нужен `agy` 1.6.0 или новее (мост запускает его с `--no-server`). Один раз запустите `agy` руками в
папке `AGY_CWD` (по умолчанию домашняя), войдите в аккаунт и ответьте на вопрос о доверии к папке: пока
такой вопрос на экране, мост не звонит.

Быстрый старт (переиспользует `.venv`, `.env` и `caller.session` из корня репозитория):

```bash
cp antigravity/.env.example antigravity/.env   # опционально: голос, скорость, модель, язык прайминга
./antigravity/call.sh --check                  # проверить ключи, сессию и аудио
./antigravity/call.sh --dry-run                # тест agy /voice live без звонка в Telegram
./antigravity/call.sh                          # позвонить в Telegram
./antigravity/ctl.sh speaker Finn              # сменить голос прямо во время звонка
./antigravity/call.sh hangup                   # вежливо положить трубку
```

#### Смена голоса во время звонка

Gemini Live выбирает голос, когда начинается живая сессия, и внутри идущей сессии сменить его не
может (Live API принимает голос только в настройках при старте сессии). Значит, для нового голоса
нужна новая живая сессия. `pty_bridge.py` делает это сам: набирает `/voice speaker <Имя>`, потом
`/voice stop` и `/voice live`. Разговор в `agy` остаётся тем же, так что новый голос помнит, о чём
говорили, а звонок в Telegram не обрывается. В трубке будет 1-2 секунды тишины, потом новый голос;
возможно, он подождёт, пока вы что-нибудь скажете.

Попросить можно тремя способами, все идут в одну очередь:

1. **Сообщением в Telegram (работает всегда).** Во время звонка отправьте звонящему аккаунту
   обычное сообщение с того телефона, по которому говорите: имя голоса (`Finn` или `Финн`),
   `мужской` / `женский` (следующий голос этого типа), `скорость 1.3`, `громкость 80` или
   `голоса` (список). Ответ придёт в чат. Это не зависит от того, понял ли вас Gemini. Считается
   только личный чат с `CALL_TO`, не группы. Выключается через `TG_CONTROL=0`.
2. **Голосом.** Скажите Gemini «смени голос на Лору». Он запустит `ctl.sh speaker Lora`; для этого
   нужен агент `tg-call` из `examples/agent.md` (он разрешает команды без подтверждения) с настоящим
   путём к `ctl.sh`. При продолжении старого разговора (`-r`) агент и прайминг не включаются, и
   голосом может не сработать; тогда пишите сообщением.
3. **Из терминала:** `./antigravity/ctl.sh speaker Finn`.

Перезапуск ждёт, пока агент закончит ход и Gemini договорит (в строках статуса agy нет
`esc to cancel`, `speaking` или `thinking` в течение `VOICE_SWITCH_QUIET` секунд, но не дольше
`VOICE_SWITCH_MAX_WAIT`), чтобы не обрывать ответ на полуслове. Остановка, которую мост делает сам,
не кладёт трубку в Telegram. Если ваш `agy` уже меняет голос по `/voice speaker` без перезапуска,
поставьте `VOICE_SWITCH_RESTART=0`. Если голос не сменился, смотрите вывод моста в терминале и
`antigravity/agy.log`.

### Лицензия

MIT, см. [LICENSE](LICENSE).

---

**Abuz AI** · Telegram: [t.me/abuz_ai](https://t.me/abuz_ai) (AI tools, free access, agents / ИИ-инструменты, халява, агенты) · YouTube: [@tropoklad](https://www.youtube.com/@tropoklad)
