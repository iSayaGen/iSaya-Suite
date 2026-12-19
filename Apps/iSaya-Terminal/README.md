<h1 align="center">
  <img src="docs/header.png" width="440" alt="iSaya Terminal">
</h1>

<p align="center">A live, local dashboard that shows what your AI coding agent is doing.</p>

<p align="center">
  <img src="https://img.shields.io/badge/Windows-10%20%7C%2011-0078D4" alt="Windows 10 | 11">
  <img src="https://img.shields.io/badge/Python-3.11%2B-3776AB" alt="Python 3.11+">
  <img src="https://img.shields.io/badge/adapter-Claude%20Code-d97757" alt="Adapter included: Claude Code">
  <img src="https://img.shields.io/badge/other%20agents-through%20adapters-8b8a86" alt="Other agents: through adapters">
  <img src="https://img.shields.io/badge/source--available-PolyForm%20Shield-8b8a86" alt="Source-available: PolyForm Shield 1.0.0">
</p>

While an agent works, iSaya Terminal shows every session, its plan, the files it writes and what it needs from you,
around an animated 3D design. It is not tied to one agent: an adapter for Claude Code is included, and
[others can be added](#other-agents). It runs on `127.0.0.1` only: your data stays on your computer.

![iSaya Terminal in demo mode](docs/screenshot.png)

<p align="center">
  <img src="docs/morph.webp" width="49%" alt="The Ember Core design morphing into Cipher Globe">
  <img src="docs/zoom.webp" width="49%" alt="A slow zoom through the Ember Core shell into its core">
</p>

## Features

- **Sessions at a glance:** what each one is doing now, its plan as a progress bar, "needs you" alerts, finished recaps.
- **Previews:** every HTML page, SVG, image or Markdown file an agent writes, as a gallery. Pin comments and copy them back as feedback.
- **Live feed, timeline and daily summary** of prompts, edits, commands and errors.
- **Later inbox and board:** park ideas mid-task, see every session by state.
- **Skills, mods and token usage:** what is installed, which sessions cost the most, whether a prompt cache is still warm.
- **A cheat sheet that writes itself:** every command of your mods, each variation with a short explanation. One yes, and new mods are
  added by a small helper in the next session you start. Your own changes always stay.
- **Your older sessions too:** on the first start it offers to add the sessions you had before the install. Read on your computer, no AI.
- **Session vault** (optional): keeps a copy of every session, searchable and backed up.
- **Settings in one window:** your name, session copies, older sessions, the cheat sheet and sound, each with a plain sentence.
- **Your name on it:** "Nova Terminal" instead of "iSaya Terminal", in every iSaya app. Click the name at the top to change it.
- **Designs:** particle spheres, 3D space and Matrix-style letter worlds that grow with your work and can move with your music.

## Tech stack

- **Server and hooks:** Python 3.11+, standard library only (nothing to `pip install`).
- **Page:** plain HTML, CSS and JavaScript with a canvas renderer. No framework, no CDN.
- **Window:** a Chrome app window.
- **Shared library:** [iSaya Core](../../Libs/isaya-core/README.md), in the same repo.
- **Optional:** `numpy` and `soundcard` for the music visualizer.

## Install

You need Windows 10 or 11, Python 3.11+, Git, Google Chrome and an up-to-date Claude Code.

iSaya Terminal is part of the [iSaya-Suite repo](../../README.md), together with iSaya md, iSaya db and the shared library.
The [install guide](../../INSTALL.md) sets everything up with one clone and one setup script, which also runs the
Terminal's own install below.

**By hand:**

```powershell
git clone https://github.com/iSayaGen/iSaya-Suite "$env:USERPROFILE\Code\iSaya-Suite"
```

```powershell
cd "$env:USERPROFILE\Code\iSaya-Suite\Apps\iSaya-Terminal"
```

```powershell
python isaya.py install
```

```powershell
python launch.py
```

`install` adds iSaya's hooks and two skills (`/note`, `/isaya-cheatsheet`) to Claude Code, makes the data folders and asks whether to turn the
vault on. It changes nothing else. To see the changes first, run `python isaya.py install --dry-run`.

If `python` is a virtual environment, the hooks use its base Python instead, and `install` says which one.

## Use

Click **iSaya Terminal** in the Start menu (the setup puts it there), or run `python launch.py`. A second click brings the open
window to the front. Closing the window also stops its small server; your sessions are still recorded by the hooks.

| Command | What it does |
|---|---|
| `python isaya.py status` | what is connected and where your data lives |
| `python isaya.py vault search "text"` | find old sessions by what was said |
| `python isaya.py vault backup --target PATH` | back up the vault (then once a day by itself) |
| `python isaya.py vault forget ID` | remove one session from the vault (shows it first; `--yes` deletes) |
| `/note your idea` (in Claude Code) | park an idea in the Later inbox |

**Try it without an agent** (replays a recorded demo session):

```powershell
$env:ISAYA_HOME = "$env:TEMP\isaya-demo"
```

```powershell
$env:ISAYA_HARNESS = "none"
```

```powershell
Start-Process python -ArgumentList "server.py", "8766"
```

```powershell
python adapters/replay/replay.py --speed 2
```

Then open `http://127.0.0.1:8766`.

**Music visualizer** (optional, needs [uv](https://docs.astral.sh/uv/)):

```powershell
uv venv .venv --python 3.11
```

```powershell
uv pip install --python .venv/Scripts/python.exe numpy soundcard
```

## Folders it creates, and how to remove them

Your data is never stored in the app folder.

| Folder or file | What is in it | Created |
|---|---|---|
| `%APPDATA%\iSaya` | event log, preview pins, previews inbox, your settings (`local.json`) | by `install` |
| `%LOCALAPPDATA%\iSaya` | caches: the window's browser profile, thumbnails | by `install` |
| the vault, for example `%USERPROFILE%\iSaya\Vaults\iSaya-Vault` (in your private folder) | a copy of every session | only when it is on |
| `Data` in your private folder, for example `%USERPROFILE%\iSaya\Data` | Later notes, your name for the apps, your project list and session groups, your mods' cheat sheet and your settings, shared with other iSaya apps | by the setup ([iSaya Core](../../Libs/isaya-core/README.md)) |
| in `%USERPROFILE%\.claude` | hooks in `settings.json`, the skills `/note` and `/isaya-cheatsheet`, the helper agent `isaya-cheatsheet`, two backups of `settings.json` (`*.isaya-install-bak`, `*.isaya-install-bak-last`) | by `install` |
| `.venv` in the app folder | the music visualizer's packages | only if you set it up |

Outside its own hooks and skills, iSaya only reads Claude Code's folder, with three exceptions: its `/isaya-cheatsheet` skill, which holds the texts of new mods until their commands are listed (only after your yes), the mod switches you flip in its Mods
panel, and `watch-library`, where it keeps the frames and captions of videos the `/watch` mod downloaded (the videos go after 3 days).

**To remove everything:**

1. `python isaya.py uninstall` (removes the hooks, the skills and the helper agent), and the shortcuts as the [install guide](../../INSTALL.md#remove) says.
2. Delete `%APPDATA%\iSaya`, `%LOCALAPPDATA%\iSaya` and your vault folder (and its backup, if you made one).
3. Delete the two `settings.json` backups in `.claude` if you no longer want them.
4. Delete `Data` and the code folder only if you use no other iSaya app.

## Other agents

The dashboard itself knows no agent. It reads [iSaya events](docs/events.md), a small open format (one JSON line per event), and an
**adapter** writes them. Claude Code's adapter is included and is the only one so far. Another harness needs:

1. **An adapter that writes events.** Sessions, the live feed, previews, the board and the finished list then work. Any language will
   do; the harness only has to offer hooks or a session log that can be read.
2. **Optional: a provider** for what events do not carry, such as skills, token usage and the session vault. The page hides the
   panels a harness cannot fill. One harness at a time can be the provider; events can come from several.

Steps and contracts: [Adding a harness](ARCHITECTURE.md#adding-a-harness). To see it run without any agent, try the demo above.

## Security

- The server listens on `127.0.0.1` only and refuses requests from websites and from pages on other local ports.
- Every change needs a token that is new on each run.
- It serves only viewable files that a session wrote or that sit in a project folder.
- Previewed HTML and SVG files run sandboxed, so they cannot read the dashboard or act for it.

## Under the hood

```
your agent ── hooks or log ──► adapter ──► events.jsonl ──► server.py ──► dashboard page
           ◄── provider (skills, mods, usage, session names) ──┘
```

The scripts you or a program start are in this folder, their modules in `isaya_terminal/`. For Claude Code the adapter is `hook.py`
and the provider is in `adapters/claude_code/`. More: [ARCHITECTURE.md](ARCHITECTURE.md) · [DESIGN.md](DESIGN.md)

Run the tests:

```powershell
uv run --no-project --python 3.11 --with pytest pytest tests -q
```

A personal project, built and used on Windows. macOS and Linux are untested.

## License

Source-available under [PolyForm Shield 1.0.0](LICENSE.md). In short: you may use, change and share iSaya Terminal for
any purpose, including commercial work, but not to offer a product that competes with it. The license text is what counts.

Required Notice: Copyright 2026 iSayaGen (https://github.com/iSayaGen)
