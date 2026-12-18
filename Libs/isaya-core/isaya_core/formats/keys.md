# Neutral keys, format 1

How the core names a file or folder inside the shared data folder, so the same data works on every device and in every app.
Used by `comments.json` (files, trash) and `later.json` (`project`). Code: `isaya_core.keys`.

## Shape

| Key | Meaning |
|---|---|
| `<label>:<relative path>` | A path inside a root. The relative path uses `/`, keeps the spelling it was written with, and is empty for the root itself. It never holds `.`, `..` or empty parts, nor a part with `:` (a drive such as `C:`, or a stream). |
| `local:<device>:<path>` | A path in no root: valid on one device only. `<device>` is the computer's name (`platform.node()`, compared without case); `<path>` is the full local path as written. |

- **Labels:** `home` is the private iSaya folder: `$ISAYA_ROOT`, else `"home"` in `device.json` (written by setup); never
  taken from the core's own place (decision 0011). It is set on each device and never stored in the data. Other labels come from the `roots` table in `device.json` (`device.md`). A label has at least two
  characters, so a drive letter (`C:`) never looks like one, and is the same in any case (two that differ only in case are
  refused). The deepest root that holds a path wins.
- **No home root:** a device with no `"home"` in `device.json` and no `$ISAYA_ROOT` has no `home`; `migrate` refuses there, because
  every key would be device-only.
- **Comparing:** a store keys its entries by `fold(key)` (case folded on Windows) and keeps the key as written in the entry.
- **No resolving:** a path is compared as written, case and slashes folded (`ids.path_key`), never with links followed or 8.3
  names expanded. So for a listed path `p`: `path_key(local(neutral(p))) == path_key(p)`.
- **Never outside its root:** `local(key)` gives no path for a key whose relative path would leave its root (a part with `:`,
  `.`, `..` or empty), and checks the joined path is still below the root, compared as written. Data comes by sync, so a bad
  key in it must never name a file anywhere else on the disk.
- **Another device:** `local(key)` gives no path for a `local:` key of another device or a label this device does not know.
  Stores keep such entries as they are and leave them out of what they hand to apps.
- **Who converts:** only the core. Apps give and get local paths.

The literal `local:<path>` of the first plan became `local:<device>:<path>`: without the device name a reader cannot tell a
path of this device from one of another device, and would show another device's comments as lost here.
