# iSaya-db: agent notes

iSaya-db is a read-only database viewer in the iSaya look (SQLite first, behind a source adapter). Code and workspace are separate: the workspace (with STATUS.md) lives outside this repo.

## Read first
- `ARCHITECTURE.md`: how the app is built. Read it before any change.
- `filemap.md`: what each file is. Update it when files or exports change, including its contracts block.
- `docs/decisions/`: accepted decisions. Follow them; if one no longer fits, propose a superseding record and ask.

## Run and test
- Run: `python run.py [--open FILE]` (window) or `python run.py serve [--port N]` (server only).
- Lint: `uvx ruff check .` (config in `pyproject.toml`; must stay clean).
- Test: `uv run --no-project --python 3.11 --with pytest pytest tests -q` from this folder (the iSaya-Suite repo holds Apps\ and Libs\ side by side).

## Rules an agent would get wrong
- Strictly read-only: never write to a database file. The only files SQLite may create are `-wal`/`-shm` for a WAL database whose app is closed (decision 0002).
- Python standard library only in the app.
- Public repo: no personal names, user paths, ids, plans or real data in any file.
- Tests and live checks use only generated demo databases.
- Git: never `git add -A`; add files by name; conventional commits (feat:, fix:, docs:, chore:, test:); no AI attribution in commits or PRs.
- Do not create STATUS.md in this repo; it lives in the workspace.
