<h1 align="center">
  <img src="docs/header.png" width="440" alt="iSaya Core">
</h1>

<p align="center">The shared library the iSaya apps need. Not an app of its own.</p>

<p align="center">
  <img src="https://img.shields.io/badge/Windows-10%20%7C%2011-0078D4" alt="Windows 10 | 11">
  <img src="https://img.shields.io/badge/Python-3.11%2B-3776AB" alt="Python 3.11+">
  <img src="https://img.shields.io/badge/source--available-PolyForm%20Shield-8b8a86" alt="Source-available: PolyForm Shield 1.0.0">
</p>

> **There is nothing to open here.** iSaya Core comes with every clone of the [iSaya-Suite repo](../../README.md): the apps do
> not run without it. Looking for an app? Start with [iSaya Terminal](../../Apps/iSaya-Terminal/README.md), or
> [install everything](../../INSTALL.md). The Claude Code plugins work without it.

[iSaya Terminal](../../Apps/iSaya-Terminal/README.md), [iSaya md](../../Apps/iSaya-md/README.md) and
[iSaya db](../../Apps/iSaya-db/README.md) each work on their own. What they share lives here, once: where files
go, the format of shared data, and the look. It also holds the setup script for all of iSaya.

## Features

- **One setup script** for a whole device: [tools/setup.py](tools/setup.py).
- **Folder rules:** where every app keeps its data, and how to move it.
- **Shared data:** comments and quick ideas that several apps read and write safely, described in [isaya_core/formats/](isaya_core/formats/).
- **One look:** colours, fonts and one Markdown parser, served to every app. Nothing is loaded from the internet.
- **Start and stop:** one shared way to open an app from its shortcut, bring its window to the front and stop its server with the last window.
- **Version check:** each app checks that the core it finds fits (`isaya_core.API`).

## Tech stack

- Python 3.11+, standard library only (nothing to `pip install`).
- Bundled for the apps' pages: CSS tokens, two fonts and a Markdown parser built on Lezer ([THIRD-PARTY.md](THIRD-PARTY.md)).

## Install

You need Windows 10 or 11, Python 3.11+ and Git. For all of iSaya you also need Google Chrome and an up-to-date Claude Code.

iSaya Core is part of the iSaya-Suite repo, so cloning the repo gets it:

```powershell
git clone https://github.com/iSayaGen/iSaya-Suite "$env:USERPROFILE\Code\iSaya-Suite"
```

Then run the setup once. It asks for your private iSaya folder (for the shared data), shows its plan and asks before
it does anything. See the [install guide](../../INSTALL.md).

```powershell
python "$env:USERPROFILE\Code\iSaya-Suite\Libs\isaya-core\tools\setup.py"
```

## Use

You do not run iSaya Core yourself. An app looks for it in this order:

1. the folder in `$ISAYA_CORE`;
2. `"core"` in the app's `local.json`;
3. `Libs\isaya-core`, two levels above the app's folder (in the repo, `Apps\` and `Libs\` sit side by side).

The shared data folder is never guessed: it is `$ISAYA_DATA`, else `"data"` in `device.json` (written by setup). That
folder must hold the file `isaya-data.json`, which setup writes, and lie outside any git repo.

| Setup option | What it does |
|---|---|
| `--dry-run` | shows what would happen and writes nothing |
| `--yes` | goes ahead without asking |
| `--home PATH` | your private iSaya folder (data and vault go in it); asked when not given |
| `--code PATH` | the folder that holds your code repos (`code_root`, for iSaya md's Code section); default: the folder above the iSaya-Suite repo, such as `%USERPROFILE%\Code` |
| `--name TEXT` | your name for the apps: `Nova` makes "Nova Terminal"; `iSaya` keeps the names as they are; asked when not given |
| `--vault PATH` | turns iSaya Terminal's session vault on in that folder |
| `--desktop`, `--no-desktop` | icons on the desktop too, or not, without asking |
| `--remove-shortcuts` | only takes iSaya's shortcuts away again; nothing else is changed |
| `--plugins-from FOLDER` | adds a local clone of `isaya-plugins` instead of the GitHub marketplace |
| `--no-plugins` | installs no Claude Code plugins; prints the commands instead |

## Folders it creates, and how to remove them

| Folder | What is in it |
|---|---|
| `%APPDATA%\isaya-core` (or `$ISAYA_CORE_HOME`) | per-device settings (`device.json`) and backups made when data moves to a new format |
| `<your private folder>\Data` (or `$ISAYA_DATA`) | content the apps share: comments, quick ideas and your name for the apps, and the marker `isaya-data.json` |

Setup makes both. The data folder is never inside the code folder.

**To remove everything:** first remove the shortcuts (`setup.py --remove-shortcuts`) and the apps, then delete these two folders and the code folder.

## Under the hood

More: [ARCHITECTURE.md](ARCHITECTURE.md) · [decision records](docs/decisions/)

Run the tests:

```powershell
uv run --no-project --python 3.11 --with pytest pytest tests -q
```

## License

Source-available under [PolyForm Shield 1.0.0](LICENSE.md). In short: you may use, change and share iSaya Core for
any purpose, including commercial work, but not to offer a product that competes with it. The license text is what counts.

Required Notice: Copyright 2026 iSayaGen (https://github.com/iSayaGen)
