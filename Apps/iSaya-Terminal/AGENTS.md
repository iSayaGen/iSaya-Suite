# iSaya Terminal: agent notes

Local dashboard for AI coding agents. Stack: Python 3.11 standard library only (no packages), vanilla JS in `static/`, Windows.

## Tests
- Run: `uv run --no-project --python 3.11 --with pytest pytest tests -q`
- Lint: `uvx ruff check .` (config in `pyproject.toml`; must stay clean).
- Tests use tmp folders only; `tests/conftest.py` isolates every path. Never read or write real harness data, app data or a real vault in tests. Fixtures are synthetic (no real paths or ids).

## Read first
- `STATUS.md` (current work state) lives in the developer's workspace, not in this repo. If your instructions point to one, read it before work and update it after every finished task.
- `docs/decisions/`: accepted decisions. Follow them; if one no longer fits, propose a superseding record and ask.
- `ARCHITECTURE.md` before any change; update it when the architecture changes.
- `filemap.md`: what each file is for; update it when files change.
- `DESIGN.md` before any UI work.
- Event format: `docs/events.md`.

## Rules an agent would get wrong
- New modules go into `isaya_terminal/` and are imported through the package (`from isaya_terminal import paths`), never by their bare name. The app folder keeps only the scripts (decision 0021).
- Harness data (transcripts, sessions, memory) is never written. Harness config changes only through `python isaya.py install` (and `uninstall`); one exception: the app's own `/isaya-cheatsheet` skill, after the person's yes (decision 0022).
- The vault (history store) is never inside this repo or in git.
- User data lives outside the repo (`isaya_terminal/paths.py` decides where); never commit it.
- Only finished features go into this public repo. No personal names, paths or ids in code, docs or fixtures.
- Never `git add -A`; add files by name. Commit only when the user asks, with conventional messages (feat:, fix:, docs:, chore:, test:) and no AI attribution lines.
