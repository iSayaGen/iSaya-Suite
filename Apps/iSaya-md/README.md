<h1 align="center">
  <img src="docs/header.png" width="440" alt="iSaya md">
</h1>

<p align="center">A local Markdown app for the documents of your projects.</p>

<p align="center">
  <img src="https://img.shields.io/badge/Windows-10%20%7C%2011-0078D4" alt="Windows 10 | 11">
  <img src="https://img.shields.io/badge/Python-3.11%2B-3776AB" alt="Python 3.11+">
  <img src="https://img.shields.io/badge/source--available-PolyForm%20Shield-8b8a86" alt="Source-available: PolyForm Shield 1.0.0">
</p>

iSaya md shows your plain `.md` files where they live: no database, no copies. Read them as pages, edit them, pin
comments to them and hand them to an AI coding session. It runs on `127.0.0.1` only, in its own window.

![iSaya md with a plan open, its comments and the map](docs/screenshot.png)

## Features

- **Tree:** your Markdown files in four views, with your code (the Code folder, repo by repo) and your workspaces apart, and Ctrl K to open one by name. **Other folders** shows what lies outside them: your agent's own instruction files, iSaya Terminal's cheat sheet, and Markdown files your agent wrote elsewhere.
- **Page:** the file read as a page. **Edit** switches to the editor; nothing is written until you press **Done** or **Save**. Task boxes can be ticked right on the page.
- **Map:** your files as a sphere, with the open file's outline and comments.
- **Pick up:** where you left off, with recent changes, open comments and a backlog.
- **Comments:** pin a comment to a paragraph; it follows that paragraph when the file changes.
- **Hand to harness:** send a file and its ticked comments to your agent (a Claude Code session today; also an adapter).
- **+ New:** a note, post, plan or decision record from a template.
- **Pop out:** the page in a window of its own.

## Tech stack

- **Server:** Python 3.11+, standard library only (nothing to `pip install`).
- **Page:** plain JavaScript, with a bundled [CodeMirror](https://codemirror.net/) editor and DOMPurify ([THIRD-PARTY.md](THIRD-PARTY.md)). No CDN; npm is not needed to run it.
- **Window:** a Chrome app window.
- **Shared library:** [iSaya Core](../../Libs/isaya-core/README.md), in the same repo.

## Install

You need Windows 10 or 11, Python 3.11+, Git and Google Chrome.

Optional:

- [iSaya Terminal](../iSaya-Terminal/README.md), in the same repo, to list the files of your projects and to follow its live design.
- Claude Code, only for Hand to harness.

iSaya md is part of the [iSaya-Suite repo](../../README.md). The [install guide](../../INSTALL.md) sets up all of it with
one clone and one setup script (it also asks where your shared data goes).

**By hand:**

```powershell
git clone https://github.com/iSayaGen/iSaya-Suite "$env:USERPROFILE\Code\iSaya-Suite"
```

```powershell
python "$env:USERPROFILE\Code\iSaya-Suite\Libs\isaya-core\tools\setup.py"
```

```powershell
cd "$env:USERPROFILE\Code\iSaya-Suite\Apps\iSaya-md"
```

```powershell
python run.py
```

## Use

Click **iSaya md** in the Start menu (the setup puts it there). A second click brings the open window to the front. Closing the
last window also stops its small server. From a terminal:

| Command | What it does |
|---|---|
| `python run.py` | the same as the click: starts what is missing and shows the window |
| `python run.py --open <file>` | opens a Markdown file in that window |
| `python run.py serve --port 8767` | runs the server alone, at `http://127.0.0.1:8767`, until you stop it |

**Which files you see.** Your projects, your Code folder and what your agent wrote show up by themselves once iSaya Terminal has run. For up to two more folders of your own, create
`%APPDATA%\iSaya-md\local.json` (see [local.example.json](local.example.json)):

```json
{"workbench": "C:\\path\\to\\your\\drafts", "library": "C:\\path\\to\\your\\notes"}
```

## Folders it creates, and how to remove them

Your documents stay where they are. iSaya md writes to one only when you save it, tick a task box, change its status, or make a new file.

| Folder | What is in it |
|---|---|
| `%APPDATA%\iSaya-md` | your settings, what you have seen, the window's place, copies kept on edit conflicts, a run log |
| `%LOCALAPPDATA%\iSaya-md` | the window's browser profile |
| `Data` in your private folder, for example `%USERPROFILE%\iSaya\Data` | your comments and quick ideas, shared with other iSaya apps (made by the setup) |
| `%APPDATA%\isaya-core` | per-device settings shared by iSaya apps (written by the setup) |

**To remove everything:** close iSaya md, take its shortcuts away as the [install guide](../../INSTALL.md#remove) says, then delete `%APPDATA%\iSaya-md` and `%LOCALAPPDATA%\iSaya-md`.
Delete `Data`, `%APPDATA%\isaya-core` and the code folder only if you use no other iSaya app.

## Security

- The server listens on `127.0.0.1` only and refuses requests from other websites.
- It opens only the Markdown files in its list and the images they show, and writes to your documents only when you save, tick a task box, change a status or make a new file.
- A save is refused when the file changed on disk in the meantime.
- File content is cleaned before it is shown, and remote images load only after you click.

## Under the hood

More: [ARCHITECTURE.md](ARCHITECTURE.md) · [decision records](docs/decisions/)

Run the tests:

```powershell
uv run --no-project --python 3.11 --with pytest pytest tests -q
```

A personal project, built and used on Windows. macOS and Linux are untested.

## License

Source-available under [PolyForm Shield 1.0.0](LICENSE.md). In short: you may use, change and share iSaya md for
any purpose, including commercial work, but not to offer a product that competes with it. The license text is what counts.

Required Notice: Copyright 2026 iSayaGen (https://github.com/iSayaGen)
