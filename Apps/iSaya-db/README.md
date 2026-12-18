<h1 align="center">
  <img src="docs/header.png" width="440" alt="iSaya db">
</h1>

<p align="center">A local, read-only viewer for SQLite databases.</p>

<p align="center">
  <img src="https://img.shields.io/badge/Windows-10%20%7C%2011-0078D4" alt="Windows 10 | 11">
  <img src="https://img.shields.io/badge/Python-3.11%2B-3776AB" alt="Python 3.11+">
  <img src="https://img.shields.io/badge/source--available-PolyForm%20Shield-8b8a86" alt="Source-available: PolyForm Shield 1.0.0">
</p>

Open a database file and look around: a schema diagram, the tables, the rows and the links between them, without
any risk of changing your data. It runs on `127.0.0.1` only, in its own window.

![iSaya db showing a database as a diagram, one table selected](docs/screenshot.png)

## Features

- **Schema diagram:** your tables and how they are related.
- **Data grid:** sort, filter, search and page through large tables; export to CSV.
- **Follow relations:** click a foreign key to jump to the row it points to, or see what points to a row.
- **Column facts:** counts, ranges and the most common values.
- **Query box:** run `SELECT` statements, with suggestions, history and saved queries.
- **Live reload:** the view follows the file when another program changes it.
- **Read-only:** it never writes to your database. (SQLite itself may create `-wal` and `-shm` files next to a WAL database whose app is closed.)

## Tech stack

- **Server:** Python 3.11+ and its built-in `sqlite3`, standard library only (nothing to `pip install`).
- **Page:** plain HTML, CSS and JavaScript. No framework, no build step, no CDN.
- **Window:** a Chrome app window.
- **Shared library:** [iSaya Core](../../Libs/isaya-core/README.md), in the same repo.

## Install

You need Windows 10 or 11, Python 3.11+, Git and Google Chrome.

Optional: [iSaya Terminal](../iSaya-Terminal/README.md), in the same repo. iSaya db then follows its live design, and
the Terminal can open your databases with one click.

iSaya db is part of the [iSaya-Suite repo](../../README.md). The [install guide](../../INSTALL.md) sets up all of it with
one clone and one setup script.

**By hand:**

```powershell
git clone https://github.com/iSayaGen/iSaya-Suite "$env:USERPROFILE\Code\iSaya-Suite"
```

```powershell
cd "$env:USERPROFILE\Code\iSaya-Suite\Apps\iSaya-db"
```

```powershell
python run.py
```

## Use

Click **iSaya db** in the Start menu (the setup puts it there) and paste the full path of a database into the box at the top. A
second click brings the open window to the front. Closing the window also stops its small server. From a terminal:

| Command | What it does |
|---|---|
| `python run.py` | the same as the click: starts what is missing and shows the window |
| `python run.py --open <file>` | opens that database |
| `python run.py serve --port 8768` | runs the server alone, for any browser at `http://127.0.0.1:8768`, until you stop it |

**Try it with demo data** (a made-up database):

```powershell
python tools/make_demo_db.py --out demo/demo.db
```

```powershell
python run.py --open demo/demo.db
```

## Folders it creates, and how to remove them

| Folder | What is in it |
|---|---|
| `%APPDATA%\iSaya-db` | recent files, saved queries, your settings (`local.json`, see [local.example.json](local.example.json)), a run log |
| `%LOCALAPPDATA%\iSaya-db` | the window's browser profile |

**To remove everything:** close iSaya db, take its shortcuts away as the [install guide](../../INSTALL.md#remove) says, then delete those two folders.
Delete the code folder only if you use no other iSaya app.

## Security

- The server listens on `127.0.0.1` only and refuses requests from other websites.
- A database is opened read-only, and the query box refuses everything but reading statements.
- Network paths are refused, and full file paths are never sent back to the page.

## Under the hood

A source adapter does all the reading, so other database types can be added later.
More: [ARCHITECTURE.md](ARCHITECTURE.md) · [decision records](docs/decisions/) · [THIRD-PARTY.md](THIRD-PARTY.md)

Run the tests (some use Node and are skipped without it):

```powershell
uv run --no-project --python 3.11 --with pytest pytest tests -q
```

A personal project, built and used on Windows. macOS and Linux are untested.

## License

Source-available under [PolyForm Shield 1.0.0](LICENSE.md). In short: you may use, change and share iSaya db for
any purpose, including commercial work, but not to offer a product that competes with it. The license text is what counts.

Required Notice: Copyright 2026 iSayaGen (https://github.com/iSayaGen)
