<h1 align="center">
  <img src="docs/header.png" width="720" alt="iSaya Suite: local tools for working with AI coding agents on Windows, in one look">
</h1>

<p align="center">See what your AI coding agent is doing, read what it writes, look into the data it builds.<br>On your own computer, in one look.</p>

<p align="center">
  <img src="https://img.shields.io/badge/Windows-10%20%7C%2011-0078D4" alt="Windows 10 | 11">
  <img src="https://img.shields.io/badge/Python-3.11%2B-3776AB" alt="Python 3.11+">
  <img src="https://img.shields.io/badge/runs-locally-8b8a86" alt="Runs locally">
  <img src="https://img.shields.io/badge/source--available-PolyForm%20Shield-8b8a86" alt="Source-available: PolyForm Shield 1.0.0">
</p>

AI coding agents work fast and leave a lot behind: sessions, plans, Markdown files, databases. iSaya Suite keeps you
in the picture without reading every line.

**iSaya Terminal** follows your agent live: every session, its plan, the files it writes and what it needs from you.
**iSaya md** opens your project's Markdown as pages, with comments you can hand back to the agent. **iSaya db** shows
any SQLite database as a diagram and a table view, read-only. Each app works on its own; together they share one core,
one setup and one look.

![iSaya Terminal, iSaya md and iSaya db with demo data](docs/overview.png)

## The apps

| App | What it does |
|---|---|
| <img src="Apps/iSaya-Terminal/icon.svg" width="20" alt=""> [iSaya Terminal](Apps/iSaya-Terminal/README.md) | a live dashboard for your agent: every session, its plan and progress, the files it writes, token usage, and a searchable vault of past sessions |
| <img src="Apps/iSaya-md/icon.svg" width="20" alt=""> [iSaya md](Apps/iSaya-md/README.md) | your Markdown files as pages: read, edit and comment, then hand a file with its comments to your agent |
| <img src="Apps/iSaya-db/icon.svg" width="20" alt=""> [iSaya db](Apps/iSaya-db/README.md) | a read-only viewer for SQLite: schema diagram, data grid, relations and queries |

All three run on [iSaya Core](Libs/isaya-core/README.md), the shared library in this repo: one setup script, folder rules, data formats and
the look. Three Claude Code plugins belong to iSaya too: [iSaya Plugins](https://github.com/iSayaGen/iSaya-Plugins).
The setup here installs them for you.

## Highlights

- **Local.** Every app runs on your computer, on `127.0.0.1`, with no account and no cloud service of its own.
- **Nothing extra to install.** Python's standard library only: no packages needed, no build step, nothing loaded from the internet.
- **Your files stay where they are.** iSaya md and iSaya db open them in place and never copy them; iSaya db never writes.
- **One setup, one look.** One script installs everything, and iSaya md and iSaya db follow iSaya Terminal's live design.
- **Your name on it.** Call it "Nova Terminal" instead of "iSaya Terminal", in every app.

## Works with any harness

iSaya Terminal is built on adapters. It reads [iSaya events](Apps/iSaya-Terminal/docs/events.md), a small open format,
and an adapter turns what a harness does into those events. The adapter for Claude Code is included. Any harness with
hooks or a readable session log can get its own, and the Terminal stays the same:
[how to add an adapter](Apps/iSaya-Terminal/ARCHITECTURE.md#adding-a-harness). iSaya md and iSaya db need no agent at all.

## Install

You need Windows 10 or 11, Python 3.11+, Git and Google Chrome. The live view of iSaya Terminal needs a harness with
an adapter (the one for Claude Code is included); the plugins need Claude Code.

```powershell
git clone https://github.com/iSayaGen/iSaya-Suite "$env:USERPROFILE\Code\iSaya-Suite"
```

```powershell
python "$env:USERPROFILE\Code\iSaya-Suite\Libs\isaya-core\tools\setup.py"
```

The setup asks where your private iSaya folder should go, shows its plan and changes nothing until you agree. Then open
iSaya Terminal, iSaya md or iSaya db from the Start menu.

Updates, removal, and a ready prompt that lets Claude Code do the install for you: [INSTALL.md](INSTALL.md).

## Where your data lives

- **This repo holds only code.** Keep `Apps\` and `Libs\` side by side: the apps find iSaya Core that way.
- **Your data goes to a private iSaya folder** you choose (for example `%USERPROFILE%\iSaya`), never into this repo.
  The session vault lives there too, if you turn it on.

How the parts fit together: [ARCHITECTURE.md](ARCHITECTURE.md)

## Documentation

- [INSTALL.md](INSTALL.md): install, update and remove
- [ARCHITECTURE.md](ARCHITECTURE.md): how the parts fit together
- [iSaya events](Apps/iSaya-Terminal/docs/events.md): the format an adapter writes
- Each part's README: [iSaya Terminal](Apps/iSaya-Terminal/README.md), [iSaya md](Apps/iSaya-md/README.md), [iSaya db](Apps/iSaya-db/README.md), [iSaya Core](Libs/isaya-core/README.md)

## License

Source-available under [PolyForm Shield 1.0.0](LICENSE.md). In short: you may use, change and share iSaya for any
purpose, including commercial work, but not to offer a product that competes with it. The license text is what counts.

Required Notice: Copyright 2026 iSayaGen (https://github.com/iSayaGen)

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/readme/horizon-dark.svg">
    <img src="docs/readme/horizon-light.svg" width="846" alt="The edge of a planet made of dots, with a glow rising behind it">
  </picture>
</p>
