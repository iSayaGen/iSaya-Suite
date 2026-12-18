# iSaya-md: agent notes

Local Markdown app in the iSaya look. Stack: Python 3.11 standard library only at run time, vanilla JS as ES modules, one pre-built vendored bundle for CodeMirror and friends, Windows.

## Tests
- Run: `uv run --no-project --python 3.11 --with pytest pytest tests -q`
- `tests/conftest.py` isolates every path. Never read or write real data in tests; fixtures are synthetic.

## Read first
- `ARCHITECTURE.md` before any change.
- `docs/decisions/`: accepted decisions. Follow them; a change needs a new record (superseding the old one if it no longer fits).
- `filemap.md`: what each file is for.

## Rules an agent would get wrong
- All Python lives in the `isaya_md` package, so no top-level name can clash with iSaya Terminal's modules.
- The isaya-core folder is added with `sys.path.append`, never insert (`isaya_md/core_boot.py`).
- Never write another app's data. The one exception: the shared Later inbox, only through `isaya_core.notes` (`isaya_md/terminal.py`: park an idea, tick a note done or back).
- User data lives outside the repo; never commit it.
- No personal names, paths or ids in code, docs or fixtures.
- Never `git add -A`; add files by name.
- Commit only when the user asks, with conventional messages (feat:, fix:, docs:, chore:, test:) and no AI attribution lines.
