# 0005: A person's own name for the apps

Status: accepted
Date: 2026-12-17

## Context
The apps should feel like a person's own place: "Nova Terminal", "Nova md" and "Nova db" instead of "iSaya Terminal" and so on. The
person sets the name once and every app shows it, on every device. The brand must stay where others read it or where Windows and
the code need it.

## Decision
API 1.8, only additions:
- **`displayname`** owns the name. It is stored in `profile.json` in the shared data folder (`formats/profile.md`), so a synced second
  device has it too. At most 24 characters, any script, no invisible characters.
- **What changes:** the page header and the window title of each app. With a space, as in "iSaya md".
- **What keeps the brand:** repos, READMEs, folders, ids, commands, the Start menu shortcuts, and every sentence that names an app,
  such as "Open iSaya md from the Start menu".
- **Who asks:** setup, once, at a terminal (`--name` answers or changes it). Otherwise iSaya Terminal, in a popup when it first opens.
  "Keep iSaya" is an answer too. Closing the popup is not: it asks at the next start.
- **Changing it later:** a click on the name in the Terminal's header, or `setup.py --name`.
- The server writes the name into the page, escaped (`displayname.fill`). No app stops or complains when the name cannot be read.

## Reasons and alternatives
- `device.json` was rejected as the place: it is per device, so the name would have to be typed on each one.
- Renaming the shortcuts too was rejected: the search in the Start menu, the help texts and a pinned icon go by one fixed name.
- A popup in all three apps was rejected: three places to answer one question. Without the Terminal, setup asks.
- Telling open windows about a new name at once was rejected: a name changes very rarely, and the next start shows it.

## Consequences
- A new app puts `__ISAYA_NAME__` into its page and fills it with `displayname.fill`.
- iSaya md and iSaya db show a changed name after their window is opened or reloaded again.
