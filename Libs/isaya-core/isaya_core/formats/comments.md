# Comments, format 2

Comments on blocks of Markdown files, shared by every iSaya app: iSaya-md writes them (its page, `run.py pin`), the Terminal
shows them read only. A comment never touches the `.md` file.

- **Where:** the shared data folder (`places.data_folder()`): `comments.json` and `comments.lock` (one OS lock around every
  read-change-write; per device, never synced).
- **Format number:** `"v": 2`. Format 1 was iSaya-md's own `pins.json` (full local paths as keys).
- **Who writes:** only through `isaya_core.comments.Comments`: every change takes `comments.lock`, reads the file again and
  writes it whole (temp file, then replace).
- **Who reads:** writers through `Comments.data()`; display-only readers through `comments.Reader().read()`, which never locks,
  creates, renames or writes anything.

## comments.json

```
{"v": 2,
 "files": {"<fold(key)>": {"path": "<key>", "pins": [<pin>, ...]}},
 "trash": [{"path": "<key>", "pin": <pin>, "at": <seconds>}],
 "aside": ["comments.broken-<time>.json"]}
```

Keys are neutral keys (`keys.md`). `trash` holds the newest 50 deleted pins (undo), by `at`, whichever device deleted them; an entry without a usable `at`
counts as the oldest. `aside` names files that made no sense and
were kept aside; the person clears the line.

A pin:

| Field | Type | Meaning |
|---|---|---|
| `id` | string | 8 hex, unique over all files and the trash. |
| `text` | string | What the person wrote, at most 2000 characters. |
| `state` | string | `open`, `sent` (handed to a session), `needs` (the agent needs the person), `review` (done, waits for the person), `done`. |
| `el` | string | The block's kind: `heading`, `paragraph`, `list`, `quote`, `callout`, `code`, `table`, ... |
| `ts` | number | When it was made, seconds since 1970. |
| `x`, `y` | number | 0 (a block comment has no spot). |
| `anchor` | object | The block as it was when it was commented: `hash` (sha256 of the normalised block, 32 hex), `pos` (its number among the file's blocks), `heading` (the nearest heading above it, normalised, at most 200), `excerpt` (120), `sample` (2000), `size` (characters of the normalised block). Never changes on its own. |
| `report`, `reason` | string | What the agent said (`reason` when it needs the person). |
| `before`, `auto` | string, bool | While sent: the state to go back to, and whether an agent's `done` counts as done. |

Normalised: runs of ASCII white space become one space, the ends go (`comments.normalise`, `normalise` in
`web/isaya-blocks.js`; `tests/pins-vectors.json` holds both to the same answers). Where a comment sits now is worked out by the
page from the saved text with the shared block parser and is never stored.

## Rules

- Unknown fields (top level, entries, pins) are kept when the file is written again.
- An entry whose key has no path on this device is left out of what apps see and written back as it was.
- A file that is not a valid format-2 store is kept aside as `comments.broken-<time>.json` and the store starts empty, with a
  line for the person. A newer format is refused with a line and left as it is. A file that cannot be read right now is never
  overwritten.
- While a live old `pins.json` FILE is in the data folder (or, on a device where iSaya-md's earlier move never ran, in its own
  folder: `$ISAYA_MD_HOME`, else `%APPDATA%\iSaya-md`), every writer call refuses with a line naming `python -m isaya_core migrate`;
  the reader shows nothing and says why.

## Move from pins.json (migrate)

`python -m isaya_core migrate --report` says what is where, prints every file's old path, its neutral key and the path that key
comes back as, and changes nothing. `python -m isaya_core migrate`:

1. finds the one live old `pins.json` (the data folder's, or iSaya-md's own folder's on a device where its earlier move never ran;
   two live ones are refused) and takes its `pins.lock` and `comments.lock` (in a fixed order);
2. reads `pins.json` (format 1) and `comments.json` (if any) exactly; a file that is not a valid store, or holds one pin id twice,
   is refused and nothing moves; a path whose key would not come back as the same file refuses the run, and so does a device with
   no home root (every key would be device-only);
3. backs up both into `<core home>\backups\<YYYYmmdd-HHMMSS>\` with `hashes.txt`;
4. merges by pin id (a pin already in `comments.json` wins; every deleted pin is kept, the 50-limit applies from the next change)
   and checks the result in memory: per file the same pins, each byte for byte (anchors included), the deleted ones, and every
   comment whose file is gone still counted as such; a failed check writes nothing;
5. writes `comments.json`, reads it back and checks it again, and that `pins.json`'s bytes still match the backup; a failed check
   puts `comments.json` back as it was (`pins.json` stays live), so a second run starts clean;
6. leaves the tripwire: `pins.json.moved-<date>` and a folder named `pins.json` holding `MOVED.txt` (a folder with a file syncs).

A second run says "already moved". **Rollback** (by hand): stop the apps, remove the folder `pins.json`, rename
`pins.json.moved-<date>` back to `pins.json`, delete `comments.json`, restore the old code.
