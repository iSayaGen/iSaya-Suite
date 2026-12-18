# isaya-core: agent notes

The shared library every iSaya app uses. Code and workspace are separate: the workspace (with STATUS.md) lives outside this repo.

## Read first
- `ARCHITECTURE.md`: layout and rules. Read it before any change.
- `filemap.md`: what each file is. Update it when files or exports change, including its contracts block.
- `docs/decisions/`: accepted decisions. Follow them; if one no longer fits, propose a superseding record and ask.

## Run and test
- Test: `python -m pytest` from this folder (the iSaya-Suite repo holds Apps\ and Libs\ side by side) (or `uv run --no-project --python 3.11 --with pytest python -m pytest`).
- Gate for every change: `powershell -File tools\check-apps.ps1` (every app's tests against this core, real data unchanged).
- Golden outputs: `python tools\golden.py check`.

## Rules an agent would get wrong
- Python standard library only. Nothing is read or written at import.
- Only code that two or more apps use goes in. Only add; mark something as going away for one version before removing it; adding bumps the minor of `API`, removing or renaming the major.
- Tests never touch real folders: they set `ISAYA_DATA` and `ISAYA_CORE_HOME` to temp. Under pytest the core refuses its defaults.
- `places._real_paths_for_check_apps()` is for `tools/datacheck.py` only, never for app code.
- Public repo: no personal names, user paths, ids, plans or real data in any file.
- Git: never `git add -A`; add files by name; conventional commits (feat:, fix:, docs:, chore:, test:); no AI attribution in commits or PRs.
- Do not create STATUS.md in this repo; it lives in the workspace.
