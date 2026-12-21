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
  types `/voice call` into the terminal of the Claude Code session (`type_into.py`, TIOCSTI via sudo).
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
- `sudo` and `sysctl dev.tty.legacy_tiocsti=1` for typing into Claude's terminal (read
  [Security](#security) first).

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

Allow typing into the terminal (see [Security](#security) for what this means):

```bash
# 1. TIOCSTI is off by default since Linux 6.2
echo 'dev.tty.legacy_tiocsti = 1' | sudo tee /etc/sysctl.d/90-tiocsti.conf
sudo sysctl --system

# 2. a root-owned copy of type_into.py, so nobody can edit what runs as root
sudo install -o root -g root -m 0755 type_into.py /usr/local/libexec/claude-type-into.py

# 3. passwordless sudo for exactly that script
echo "$USER ALL=(root) NOPASSWD: /usr/bin/python3 -I /usr/local/libexec/claude-type-into.py *" |
  sudo tee /etc/sudoers.d/claude-type-into
sudo chmod 440 /etc/sudoers.d/claude-type-into && sudo visudo -c
```

and set `TYPE_INTO=/usr/local/libexec/claude-type-into.py` in `.env`.

### `.env`

| Variable | Meaning |
|---|---|
| `TG_API_ID`, `TG_API_HASH` | your app credentials from my.telegram.org |
| `TG_SESSION` | Telethon session of the calling account, default `./caller` |
| `CALL_TO` | who to call: numeric user id or `@username` |
| `RING` | seconds to ring, default 45 |
| `MAXLEN` | max call length in seconds, default 1800 |
| `TYPE_WAIT` | seconds to wait for Claude to finish its turn before typing, default 20 |
| `TYPE_INTO` | path of `type_into.py` to run with sudo, default the one in the repo |
| `BEFORE_CALL`, `AFTER_CALL` | optional shell hooks, e.g. stop and restart another script that uses the same session |
| `PY` | Python of the venv, default `.venv/bin/python` |

Check the setup without calling anyone:

```bash
.venv/bin/python call.py --check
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
- `call.sh` needs Linux (TIOCSTI, PipeWire/PulseAudio); on a Mac it hands over to [`macos/`](#macos).
  On Windows use [`windows/`](#windows).

### Security

- **TIOCSTI** pushes bytes into a terminal's input as if they were typed. Linux 6.2 disabled it by
  default (`dev.tty.legacy_tiocsti=0`) because it is a classic privilege-escalation trick: a program
  running in your terminal, for example after `su` or inside a sandbox, can inject commands into the
  shell that started it. Setting `legacy_tiocsti=1` brings that back for every process on the
  machine. Only do it on a single-user machine you control, and set it back to `0` if you stop using
  this project.
- **sudo** is needed because the Claude session's terminal is not the controlling terminal of
  `call.sh`. The sudoers rule above lets your user run one script as root. Anything running as your
  user, including Claude itself, can use it to type into your Claude sessions, which could also
  answer Claude's own permission prompts. That is why the rule points at a **root-owned copy**, and
  why `type_into.py`:
  - only types into terminals owned by the user who ran sudo;
  - only types into processes that are Claude Code sessions (`~/.claude/sessions/<pid>.json`);
  - never types while the session is waiting on a prompt.
- **The voice on the call is your Claude Code session** with all its access: files, shell, tools,
  secrets it can read. Whoever is on the line can ask it to do things. Call only yourself or people
  you fully trust with that session.
- **Do not call strangers.** Unsolicited automated calls are spam, break Telegram's Terms of Service
  and will get the account limited or banned. `CALL_TO` is meant to be you.
- Keep `.env` and `*.session` private: the session file is a full login to the Telegram account.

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
- The Security notes above still hold, except the TIOCSTI and sudo parts: anything running as your
  Windows user can type into your own console windows anyway.

### macOS

Experimental. The same call, without PipeWire, `sudo` or TIOCSTI. On a Mac `./call.sh` hands over
to [`macos/call.py`](macos/call.py), so the commands and the skill stay the same. For the length of
the call it makes two BlackHole devices your default output and input, and types `/voice call` into
Claude Code through a small terminal wrapper, [`macos/claude.sh`](macos/claude.sh). No sudo, no
Accessibility permission and no system settings are needed.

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
   echo "alias claude='$PWD/macos/claude.sh'" >> ~/.zshrc
   ```
   The wrapper runs the real `claude` in its own terminal and passes everything through, so
   nothing changes for you. It works in Terminal, iTerm2, Ghostty, Warp and the terminal of
   VS Code or Cursor. A session started without it cannot be called into.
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
- How typing works: the wrapper keeps a pipe `~/.claude-calls/<pid>.fifo`, readable and writable by
  your user only; what is written there arrives in Claude Code as keyboard input. The Security notes
  above still hold, except the TIOCSTI and sudo parts: anything running as your Mac user can type
  into your wrapped Claude sessions through it, which is no more than it can do to your terminal
  anyway.
- The Antigravity (`agy`) part is still Linux only.

### Google Antigravity CLI (Gemini Live)

The [`antigravity/`](antigravity/) directory adds standalone support for **Google Antigravity CLI (`agy` `/voice live`, powered by Gemini Live)** without touching the Claude Code setup:

- **No `sudo`, no `TIOCSTI`**: [`antigravity/pty_bridge.py`](antigravity/pty_bridge.py) spawns `agy` inside its own PTY and bridges audio via `agy_ear` / `agy_mouth` null sinks.
- **Fast replies**: launches `agy` with `--model gemini-helium --effort low` by default (does not overwrite your global `agy` settings).
- **Call-aware priming + custom agent**: runs a short priming turn while the phone is ringing so Gemini Live knows it is on a Telegram call (and won't tell you to click a "gear icon"). Copy [`antigravity/examples/agent.md`](antigravity/examples/agent.md) to `~/.gemini/config/agents/tg-call/agent.md` and [`antigravity/examples/SKILL.md`](antigravity/examples/SKILL.md) to `~/.gemini/config/skills/agy-call/SKILL.md`.
- **Live mid-call voice switching**: run [`antigravity/ctl.sh`](antigravity/ctl.sh) (or ask the agent during the call!) to switch among the 9 Gemini Live voices (`Arlo`, `Finn`, `Gero`, `Olin`, `Fola`, `Lora`, `Cleo`, `Tari`, `Neno`), playback speed, volume, or full-duplex barge-in. When switching speakers mid-call, `pty_bridge.py` seamlessly bounces `/voice stop` -> `/voice live` (~1.5 s) without dropping the Telegram call.
- **Auto-hangup**: when voice chat ends (`Stopped voice chat`), the bridge sends `SIGINT` to `call.py` for a polite `leave_call`.

Quick start (reuses the repo's `.venv`, `.env`, and `caller.session`):

```bash
cp antigravity/.env.example antigravity/.env   # optional overrides (voice, speed, model, prompt)
./antigravity/call.sh --check                  # verify credentials, session, audio
./antigravity/call.sh --dry-run                # test agy /voice live without dialing
./antigravity/call.sh                          # place a Telegram voice call
./antigravity/ctl.sh speaker Finn              # switch voice live mid-call
./antigravity/call.sh hangup                   # hang up politely
```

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
  скрипт впечатывает `/voice call` в терминал сессии Claude Code (`type_into.py`, TIOCSTI через sudo).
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
- `sudo` и `sysctl dev.tty.legacy_tiocsti=1`, чтобы печатать в терминал Claude (сначала прочитайте
  раздел «Безопасность»).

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

Разрешить печать в терминал (что это значит, см. «Безопасность»):

```bash
# 1. TIOCSTI выключен по умолчанию с Linux 6.2
echo 'dev.tty.legacy_tiocsti = 1' | sudo tee /etc/sysctl.d/90-tiocsti.conf
sudo sysctl --system

# 2. копия type_into.py, принадлежащая root, чтобы никто не правил то, что идёт от root
sudo install -o root -g root -m 0755 type_into.py /usr/local/libexec/claude-type-into.py

# 3. sudo без пароля ровно для этого скрипта
echo "$USER ALL=(root) NOPASSWD: /usr/bin/python3 -I /usr/local/libexec/claude-type-into.py *" |
  sudo tee /etc/sudoers.d/claude-type-into
sudo chmod 440 /etc/sudoers.d/claude-type-into && sudo visudo -c
```

и в `.env` прописать `TYPE_INTO=/usr/local/libexec/claude-type-into.py`.

### `.env`

| Переменная | Что это |
|---|---|
| `TG_API_ID`, `TG_API_HASH` | ключи вашего приложения с my.telegram.org |
| `TG_SESSION` | сессия Telethon звонящего аккаунта, по умолчанию `./caller` |
| `CALL_TO` | кому звонить: числовой id или `@username` |
| `RING` | сколько секунд звонить, по умолчанию 45 |
| `MAXLEN` | потолок разговора в секундах, по умолчанию 1800 |
| `TYPE_WAIT` | сколько секунд ждать конца хода Claude перед печатью, по умолчанию 20 |
| `TYPE_INTO` | путь к `type_into.py` для sudo, по умолчанию тот, что в репозитории |
| `BEFORE_CALL`, `AFTER_CALL` | необязательные команды до и после звонка, например погасить и снова поднять другой скрипт на той же сессии |
| `PY` | Python из venv, по умолчанию `.venv/bin/python` |

Проверить настройку без звонка:

```bash
.venv/bin/python call.py --check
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
- `call.sh` рассчитан на Linux (TIOCSTI, PipeWire/PulseAudio); на Маке он передаёт работу
  [`macos/`](#macos-1). На Windows есть [`windows/`](#windows-1).

### Безопасность

- **TIOCSTI** подкладывает байты во ввод терминала, как будто их набрали с клавиатуры. С Linux 6.2
  он выключен по умолчанию (`dev.tty.legacy_tiocsti=0`): это классический способ повысить права.
  Программа в вашем терминале, например после `su` или в песочнице, может впечатать команды в
  оболочку, которая её запустила. `legacy_tiocsti=1` возвращает эту возможность всем процессам
  машины. Включайте только на своей однопользовательской машине и верните `0`, если проект больше
  не нужен.
- **sudo** нужен, потому что терминал сессии Claude не управляющий терминал `call.sh`. Правило
  sudoers выше даёт вашему пользователю запускать один скрипт от root. Всё, что работает от вашего
  пользователя, включая самого Claude, сможет печатать в ваши сессии Claude, а значит и отвечать на
  его же запросы разрешений. Поэтому правило указывает на **копию, принадлежащую root**, а
  `type_into.py`:
  - печатает только в терминалы пользователя, который вызвал sudo;
  - только в процессы, которые являются сессиями Claude Code (`~/.claude/sessions/<pid>.json`);
  - никогда не печатает, пока сессия ждёт ответа на запрос.
- **Голос в трубке и есть ваша сессия Claude Code** со всеми её доступами: файлы, оболочка,
  инструменты, секреты, которые она может прочитать. Кто на линии, тот может попросить её что-то
  сделать. Звоните только себе или людям, которым доверяете эту сессию.
- **Не звоните незнакомым.** Непрошеные автоматические звонки это спам и нарушение условий Telegram,
  аккаунт ограничат или забанят. `CALL_TO` задуман как вы сами.
- Держите `.env` и `*.session` при себе: файл сессии даёт полный вход в аккаунт Telegram.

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
- Раздел «Безопасность» выше в силе, кроме частей про TIOCSTI и sudo: всё, что работает от вашего
  пользователя Windows, и так может печатать в ваши консольные окна.

### macOS

Экспериментально. Тот же звонок, но без PipeWire, `sudo` и TIOCSTI. На Маке `./call.sh` сам передаёт
работу [`macos/call.py`](macos/call.py), поэтому команды и скилл те же. На время звонка скрипт делает
два устройства BlackHole выходом и входом звука по умолчанию и впечатывает `/voice call` в Claude Code
через маленькую обёртку терминала [`macos/claude.sh`](macos/claude.sh). Не нужны ни sudo, ни
разрешение «Универсальный доступ», ни системные настройки.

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
   echo "alias claude='$PWD/macos/claude.sh'" >> ~/.zshrc
   ```
   Обёртка запускает настоящий `claude` в собственном терминале и пропускает всё насквозь, для вас
   ничего не меняется. Работает в Терминале, iTerm2, Ghostty, Warp и терминале VS Code или Cursor.
   В сессию, запущенную без обёртки, позвонить не получится.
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
- Как работает печать: обёртка держит канал `~/.claude-calls/<pid>.fifo`, доступный только вашему
  пользователю; что туда записано, приходит в Claude Code как ввод с клавиатуры. Раздел «Безопасность»
  выше в силе, кроме частей про TIOCSTI и sudo: всё, что работает от вашего пользователя Mac, сможет
  через канал печатать в ваши сессии Claude под обёрткой, но оно и так может делать это с вашим
  терминалом.
- Часть для Antigravity (`agy`) пока только для Linux.

### Google Antigravity CLI (Gemini Live)

В папке [`antigravity/`](antigravity/) добавлена полностью независимая поддержка **Google Antigravity CLI (`agy` `/voice live` на базе Gemini Live)** — контур Claude Code не затронут:

- **Без `sudo` и `TIOCSTI`**: [`antigravity/pty_bridge.py`](antigravity/pty_bridge.py) запускает `agy` прямо в собственном PTY и прокидывает звук через отдельные null-sink'и `agy_ear` / `agy_mouth`.
- **Быстрые ответы**: по умолчанию запускает `agy` с `--model gemini-helium --effort low` (глобальный дефолт `agy` не меняется).
- **Контекст звонка и кастомный агент**: пока идёт гудок, делает короткий прайминг, чтобы Gemini Live понимал, что это звонок в Telegram (и не отправлял в «шестерёнку настроек»). Скопируйте [`antigravity/examples/agent.md`](antigravity/examples/agent.md) в `~/.gemini/config/agents/tg-call/agent.md`, а [`antigravity/examples/SKILL.md`](antigravity/examples/SKILL.md) в `~/.gemini/config/skills/agy-call/SKILL.md`.
- **Смена голоса прямо во время разговора**: через [`antigravity/ctl.sh`](antigravity/ctl.sh) (или просто попросив агента голосом) можно на лету менять любой из 9 голосов Gemini Live (`Arlo`, `Finn`, `Gero`, `Olin`, `Fola`, `Lora`, `Cleo`, `Tari`, `Neno`), скорость, громкость и full-duplex. При смене голоса мост сам бесшовно перезапускает `/voice stop` -> `/voice live` (~1.5 сек), не сбрасывая звонок в Telegram.
- **Автосброс**: когда голосовой чат завершается (`Stopped voice chat`), мост сам отправляет `SIGINT` в `call.py` для вежливого `leave_call`.

Быстрый старт (переиспользует `.venv`, `.env` и `caller.session` из корня репозитория):

```bash
cp antigravity/.env.example antigravity/.env   # опционально: голос, скорость, модель, язык прайминга
./antigravity/call.sh --check                  # проверить ключи, сессию и аудио
./antigravity/call.sh --dry-run                # тест agy /voice live без звонка в Telegram
./antigravity/call.sh                          # позвонить в Telegram
./antigravity/ctl.sh speaker Finn              # сменить голос прямо во время звонка
./antigravity/call.sh hangup                   # вежливо положить трубку
```

### Лицензия

MIT, см. [LICENSE](LICENSE).

---

**Abuz AI** · Telegram: [t.me/abuz_ai](https://t.me/abuz_ai) (AI tools, free access, agents / ИИ-инструменты, халява, агенты) · YouTube: [@tropoklad](https://www.youtube.com/@tropoklad)
