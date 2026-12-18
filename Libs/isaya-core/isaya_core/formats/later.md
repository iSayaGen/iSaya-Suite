# Later inbox, format 1

Ideas parked mid-task ("do this later"), shared by every iSaya app: the Terminal's Later panel, the `/note` skill
and iSaya-md's Pick up.

- **Where:** the shared data folder (`isaya_core.places.data_folder()`): `later.json` (the notes), `later-undo.json`
  (the last removals) and `later.lock` (one OS lock for both files). `isaya_core.notes.later_path()` names the file.
- **Format number:** `"v": 1` in the file. Format 0 was a plain list of the same notes, with `project` a full local path.
- **Who writes:** only through `isaya_core.notes`: `later_add(text, project)`, `later_change(id, action, project)`,
  and `python -m isaya_core.notes add "text" [project folder]`. Every change holds `later.lock`, reads the file again
  and writes it whole (temp file, then replace), as `isaya_core.store` does.
- **Who reads:** `later_list()` and `later_undo_info()` (display), iSaya-md through the same module. A reader that only
  wants to know whether the file changed asks for its size and time (`os.stat(later_path())`), never opens it.

## later.json

`{"v": 1, "notes": [...]}`: the notes, oldest first (UTF-8, a BOM is accepted on read). Unknown top-level fields are kept.

| Field | Type | Meaning |
|---|---|---|
| `id` | string | Seconds since 1970 with 3 decimals (`"1700000000.123"`), unique in the file: a second note in the same millisecond gets the next one. |
| `ts` | number | When it was parked, seconds since 1970. |
| `text` | string | The idea: white space folded to single spaces, at most 2000 characters (`MAX_TEXT`), never empty. |
| `project` | string | The project folder it was parked from, as a neutral key (`keys.md`); `""`: General. The core hands it out as the local path (a key with no path on this device as it is stored) and takes local paths (at most 300 characters); a text that is no absolute path is kept as given. |
| `done` | bool | Ticked done. |

## later-undo.json

A JSON list of removals (delete, Clear done), newest last, at most 20 (`UNDO_KEEP`). Each step:
`{"ts": number, "label": string, "items": [{"at": int, "item": <note>}]}`. `at` is where the note stood. A restore
puts the newest step's notes back at their places and skips a note whose id is already there. A new note never gets
an id that is held in this stack. A step of another shape is not counted; a restore that finds one on top drops it
and says so (StoreError), nothing else changes.

## Rules

- A file that cannot be read right now is never overwritten (StoreError). A format-0 file (a bare list) is refused with a line
  naming `python -m isaya_core migrate` and never kept aside; a newer format is refused and left as it is. Anything else that is not
  a format-1 inbox is kept aside as `later.broken-<time>.json` and the inbox starts empty.
- An entry without an id (or not an object) is skipped by every change and stays in the file as it is.
- Readers ignore unknown fields. Adding a field keeps format 1; removing or changing one starts format 2.
- `later-undo.json` stays a list; its notes carry neutral `project` keys too.

## Format 0 -> 1 (convert)

`python -m isaya_core migrate --report` prints every note's project, its key and the folder the key comes back as, and changes
nothing. `python -m isaya_core migrate` (after the move below, if one is needed) takes `later.lock`, backs up `later.json` and
`later-undo.json` into `<core home>\backups\<time>\` with `hashes.txt`, writes format 1 with neutral keys (the undo stack's notes
too), and checks every note: the same ids in the same order, every field equal except `project`, which comes back as the same
folder (a trailing separator ignored). The check runs on the converted notes before anything is written, and again on what was
written; a failure there puts both files back as they were. A project that would not come back refuses the run, and so does a
device with no home root (`keys.md`). A second run says "already format 1". The move from the Terminal's old folder (below) also
joins a shared inbox that is format 1 already (from another device), converting the old notes' projects as it copies them.

## Move from the Terminal's data folder (migrate)

Before the shared data folder, the files lived in the Terminal's data folder (`$ISAYA_HOME`, else `%APPDATA%\iSaya`,
else its app folder). `python -m isaya_core.notes migrate` moves them, and can be run again:

1. takes both `later.lock` files (in a fixed order);
2. backs up the old and new files into `<core home>\backups\<YYYYmmdd-HHMMSS>\` with `hashes.txt` (sha256 and name per
   line); never inside a data folder;
3. copies into the data folder; notes already there are merged by id and never copied over (the new one wins and is
   reported). Undo steps too: the new place's first, then the old ones not yet there, the newest 20 kept;
4. checks ids, count, the copied notes (done flags included), the undo stack, and that the old files' bytes still match
   the backup; a failed check stops here and leaves the old files in place;
5. leaves a tripwire at the old place: `later.json.moved-<date>` and `later-undo.json.moved-<date>`, and a **folder**
   named `later.json`, so an old writer fails loudly instead of starting a new file.

A second run finds the folder and says "Already moved". While a live `later.json` file is at the old place (and the
old place is not the data folder), every call except `migrate` refuses (StoreError naming `migrate`), whether or not
the data folder holds a `later.json` yet: otherwise the inbox would look empty and the first add would start a second
one.

**Rollback** (by hand): stop both apps, copy `Data\later*.json` back to the old place, remove the tripwire folder
`later.json` (and rename `later.json.moved-<date>` aside), restore the old code, run `isaya.py install`.
