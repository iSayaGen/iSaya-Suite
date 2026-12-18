<h1 align="center">
  <img src="docs/header.png" width="720" alt="iSaya Suite: local tools for working with AI coding agents on Windows, in one look">
</h1>


![iSaya Terminal, iSaya md and iSaya db with demo data](docs/overview.png)

| Part | What it is |
|---|---|
| <img src="Apps/iSaya-Terminal/icon.svg" width="20" alt=""> [iSaya Terminal](Apps/iSaya-Terminal/README.md) | a live dashboard for AI coding agents: what the agent does, right now, and a vault of past sessions |
| <img src="Apps/iSaya-md/icon.svg" width="20" alt=""> [iSaya md](Apps/iSaya-md/README.md) | reads and edits your Markdown files in place, with comments and a Later inbox |
| <img src="Apps/iSaya-db/icon.svg" width="20" alt=""> [iSaya db](Apps/iSaya-db/README.md) | a read-only viewer for SQLite databases |
| <img src="Libs/isaya-core/icon.svg" width="20" alt=""> [iSaya Core](Libs/isaya-core/README.md) | the shared library the three apps need: folder rules, data formats, the look, and the setup script |

The Claude Code plugins (iSaya Ember, iSaya Progress, iSaya Appbuilder) live in their own repo,
[iSaya Plugins](https://github.com/iSayaGen/iSaya-Plugins). The setup adds them for you.

## Not tied to one agent

iSaya Terminal does not depend on one harness (the program an AI coding agent runs in). It reads
[iSaya events](Apps/iSaya-Terminal/docs/events.md), a small open format, and an **adapter** translates what a harness does into
them. The adapter for Claude Code is included and is the only one so far. Any harness that offers hooks or a readable session
log can get its own: [how to add one](Apps/iSaya-Terminal/ARCHITECTURE.md#adding-a-harness). iSaya md and iSaya db need no agent at all.

## Install

You need Windows 10 or 11, Python 3.11+, Git and Google Chrome, and Claude Code for the live view and the plugins.

```powershell
git clone https://github.com/iSayaGen/iSaya-Suite "$env:USERPROFILE\Code\iSaya-Suite"
```

```powershell
python "$env:USERPROFILE\Code\iSaya-Suite\Libs\isaya-core\tools\setup.py"
```

Then open iSaya Terminal, iSaya md or iSaya db from the Start menu.

The setup asks for your private iSaya folder, shows its plan and asks before it does anything. Details, updates and a
prompt to let Claude Code do it: [INSTALL.md](INSTALL.md).

## Two folders

- **This repo** is code only. Keep `Apps\` and `Libs\` side by side: the apps find iSaya Core that way.
- **Your private iSaya folder** (for example `%USERPROFILE%\iSaya`) holds your data and, if you turn it on, the session
  vault. It is never inside this repo.

More: [ARCHITECTURE.md](ARCHITECTURE.md)

## License

Source-available under [PolyForm Shield 1.0.0](LICENSE.md). In short: you may use, change and share iSaya for any
purpose, including commercial work, but not to offer a product that competes with it. The license text is what counts.

Required Notice: Copyright 2026 iSayaGen (https://github.com/iSayaGen)
