---
name: note
description: Park an idea or fix for later in the iSaya Terminal "Later" inbox without acting on it now. Use only when the user types /note <text> (or explicitly asks to park/note something for later).
---
<!-- installed by iSaya Terminal from {{ISAYA_APP}}\adapters\claude_code\skills; change it there, then run: python isaya.py install -->

# /note

Park the user's text in the Later inbox and do **nothing else** with it: no planning, no edits, no follow-up work. The user is mid-task and does not want to lose the thread.

1. Run (PowerShell), passing the user's text verbatim as one quoted argument and the current working directory as the project:

```powershell
$env:PYTHONPATH = "{{ISAYA_CORE}}"; python -m isaya_core.notes add "<the text after /note>" "<current working directory>"
```

   Inside the text, replace any `"` with `'` so the argument stays one string.

2. Reply with one short line, e.g. `Parked in Later: <text>`, then continue the task you were on (if any).

If the command prints `Not parked: ...` or an error (exit code 1), nothing was saved: tell the user that line and that they can run /note again. If the text is empty, ask what to park. The idea shows in the dashboard's Later panel within ~15 s; the user sends picked ideas back to Claude from there ("Copy for Claude").
