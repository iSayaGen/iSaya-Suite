# events, format 0

What a harness did, one event per line, for iSaya Terminal's dashboard.

- **File:** `events.jsonl` in the Terminal's data folder: one JSON object per line, UTF-8, no line break inside a line.
  Append only: lines are never rewritten or deleted.
- **Format number:** `"v": 0`. A line without `v` / `harness` (written before v0) is read as `v: 0, harness: "claude-code"`.
- **Who writes:** adapters, one per harness. Claude Code's hook (`hook.py`) turns each hook payload into one event and
  appends it with the Terminal's `events.append()`, which never raises and skips a line of more than 64,000 characters.
  When the log is over about 5 MB it is first moved whole into `events-archive\overflow-<YYYYmmdd-HHMMSS>.jsonl`, and
  `events-archive\meta.json` counts the archived lines (`archived`), so event ids stay stable.
- **Who reads:** the Terminal's server. It adds `id` to each event, and `pid` (preview id) to each event with a `preview`;
  adapters never write those two.

## Fields

Required on every event:

| Field | Type | Meaning |
|---|---|---|
| `v` | int | `0` |
| `harness` | string | Who produced it, `a-z 0-9 -`, 1–40 characters (`claude-code`, `replay`) |
| `ts` | number | Unix time in seconds, > 0 (fractions allowed) |
| `session` | string | Session id, not empty, at most 64 characters (Claude Code's hook writes at most 36) |
| `cwd` | string | Folder the session works in |
| `kind` | string | One of the kinds below |
| `summary` | string | One line for people, at most 300 characters |

Optional:

| Field | Type | Meaning |
|---|---|---|
| `file` | string | Path of the file read or changed |
| `preview` | string | Same path, only for `.html .htm .svg .png .jpg .jpeg .gif .webp .md` |
| `cmd` | string | The command run, at most 300 characters |
| `url` | string | A published link |
| `plan` | list | `[{"t": text, "s": "pending" \| "in_progress" \| "completed"}]` |
| `advance` | bool | Finish the running plan step, start the next |
| `done` | list of int or null | Plan steps (1-based) to mark finished |
| `start` | int or null | Plan step (1-based) to start |
| `recap` | string | Recap of a finished task |
| `sub` | bool | Done by a helper agent |
| `event` | string | The harness's own event name (debug only, e.g. `PostToolUse`) |
| `tool` | string | The harness's own tool name (debug only, e.g. `Write`) |

Kinds: `start`, `prompt`, `plan`, `read`, `edit`, `run`, `search`, `web`, `browser`, `agent`, `skill`, `artifact`, `tool`,
`fail`, `wait`, `stop`, `done`, `other`.

Claude Code's hook maps: `SessionStart` -> `start`, `UserPromptSubmit` -> `prompt`, `PostToolUse` -> a kind from the tool,
`PostToolUseFailure` -> `fail`, `Stop` -> `stop`, `SubagentStart` / `SubagentStop` -> `agent`, `Notification` -> `wait`,
anything else -> `other`.

## Rules for readers

- Readers ignore unknown fields: adapters may carry harness-specific data.
- A reader never depends on `event` or `tool`: they differ per harness.
- Adding an optional field or a kind stays `v: 0`. Renaming or removing a field, or changing a meaning, raises `v`.

Checked in code by the Terminal's `events.validate()` (a list of problems, empty when the event is valid).
