# profile.json, format 1

What the person chose for themselves, the same on every device. Today one thing: the display name, so the apps read
"Nova Terminal", "Nova md" and "Nova db" instead of "iSaya Terminal" and so on (decision 0005).

- **Where:** the shared data folder (`isaya_core.places.data_folder()`): `profile.json` and its lock `profile.lock`.
- **Who writes:** only through `isaya_core.displayname.save(text)`: setup, and the Terminal's "Your name" window. It holds the
  lock, reads the file again and writes it whole, as `isaya_core.store` does.
- **Who reads:** every app when it serves its page (`displayname.fill`). A name changed while a window is open shows there
  after the window is opened or reloaded again.

`{"format": 1, "name": "Nova"}`

| Field | Type | Meaning |
|---|---|---|
| `format` | number | `1`. |
| `name` | string | The display name: white space folded to single spaces, at most 24 characters (`MAX`), no control or invisible characters. `""`: the apps keep the name iSaya. |

## Rules

- **The file is there = the question was answered**, also with "keep iSaya" (`name` is `""`). Only without the file does the
  Terminal ask on its first start, so a synced second device does not ask again.
- A name that is missing, broken or not allowed shows as "iSaya". It never stops an app, and nobody is asked because of it.
- The name is text a person typed: it goes into a page only escaped.
- Unknown fields are kept. A file with a newer format is never overwritten. A file that is not JSON is kept aside as
  `profile.broken-<time>.json` at the next save.
