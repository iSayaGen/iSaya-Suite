# iSaya event format, v0

The contract between a harness (Claude Code today; Hermes, OpenHands or the iSaya Harness later) and iSaya Terminal.
An **adapter** turns whatever its harness does into these events; the dashboard only reads these events.
Checked in code by `events.validate()` (`isaya_terminal/events.py`), tested in `tests/test_events.py`.

v0 describes the format iSaya has written since day one (6,000+ real events), plus two new fields (`v`, `harness`).
Old lines without them are read as `v: 0, harness: "claude-code"`, so no history is rewritten.

## Transport

- One JSON object per line (UTF-8, no line breaks inside), appended to `DATA/events.jsonl`
  (`DATA` = `%APPDATA%\iSaya`, see `isaya_terminal/paths.py`). Append only: never rewrite or delete lines.
- Adapters in Python call `events.append(rec)` (handles rotation at 5 MB and keeps event ids stable).
  Adapters in other languages append the same line themselves (later also: POST with the page token).
- Keep a line under 64 KB. Long text is shortened by the adapter (summaries end with "…").
- `id` is added by the server when it reads the log. Adapters never write it.
- `pid` (preview id) is added by the server to every event with a `preview`: the page names that file by it, never by its path. Adapters never write it.

## Fields

Required on every event:

| Field | Type | Meaning |
|---|---|---|
| `v` | int | Format version: `0` |
| `harness` | string | Who produced it: `claude-code`, `replay`, … (lower case, `a-z0-9-`) |
| `ts` | number | Unix time in seconds (fractions allowed) |
| `session` | string | Session id, stable for the whole session (max 64 chars) |
| `cwd` | string | Folder the session works in (absolute path; groups sessions into projects) |
| `kind` | string | What happened, one of the kinds below |
| `summary` | string | One line for people (max 300 chars) |

Optional, depending on `kind`:

| Field | Type | Used with | Meaning |
|---|---|---|---|
| `file` | string | edit, read | Absolute path of the file touched |
| `preview` | string | edit | Same path, only for viewable types (html, htm, svg, png, jpg, jpeg, gif, webp, md): shown in Previews |
| `cmd` | string | run | The command (max 300 chars) |
| `url` | string | artifact | Published link |
| `plan` | list | plan | Whole plan: `[{"t": "step text", "s": "pending" \| "in_progress" \| "completed"}]` |
| `advance` | bool | plan | Finish the running step, start the next one |
| `done` | list of int \| null | plan | Steps (1-based) to mark finished |
| `start` | int \| null | plan | Step (1-based) to start |
| `recap` | string | done | Full recap of the finished task |
| `sub` | bool | any | Done by a helper agent, not the main session; never wakes an idle session |
| `imported` | bool | any | Made later from the harness's own records (a session from before the install), not sent live |
| `event` | string | any | The harness's own event name (debug info, e.g. `PostToolUse`) |
| `tool` | string | any | The harness's own tool name (debug info, e.g. `Write`) |

Unknown extra fields are allowed and ignored, so adapters can carry harness-specific data.
The dashboard must never depend on `event` or `tool`: they differ per harness.

## Kinds

| Kind | Meaning | Dashboard |
|---|---|---|
| `start` | Session started (also when a finished session is opened again) | new session card; an idle session stays idle |
| `prompt` | The person sent a message | turn starts; first one becomes the session goal |
| `plan` | Plan set or advanced (`plan`, or `advance` / `done` / `start`) | plan on the card |
| `read` | A file was read | file node flashes |
| `edit` | A file was created or changed | file node flashes; `preview` goes to Previews |
| `run` | A shell command ran | live feed |
| `search` | Searched files or code | live feed |
| `web` | Web search or fetch | live feed |
| `browser` | Browser action | live feed |
| `agent` | Helper agent started, finished or was asked | live feed |
| `skill` | A skill (packaged instructions) was used | live feed |
| `artifact` | A page was published | live feed |
| `tool` | Any other tool | live feed |
| `fail` | A tool call failed | error count |
| `wait` | The harness needs the person (question, permission) | "Needs you" toast + notification |
| `stop` | The turn ended (the session is idle) | card goes idle |
| `done` | A task was finished, with a recap | "Finished" + confetti; all plan steps ticked |
| `other` | Anything else | ignored |

A harness that has no plan or recap simply never sends `plan` / `done`; the dashboard then shows less, not wrong things.

`done` is the one "finished" signal for every harness; each adapter decides what counts as finished in its harness.
Send it once per finished task, before that turn's `stop`. An adapter whose harness has no explicit finish signal may send
`done` when a turn ends finished, using the turn's last message as the recap (the Claude Code adapter does this when the
session has no `wrap_up` tool: a session with a plan, a turn that used tools, and a finished plan or no closing question;
decision 0018).

## Example

```json
{"v": 0, "harness": "claude-code", "ts": 1761686100.5, "session": "3b1f0c2e-5a7d-4e9b-8c21-6d4f9a0b7e15", "cwd": "C:\\Users\\me\\Documents\\demo-app", "kind": "edit", "summary": "Created index.html", "file": "C:\\Users\\me\\Documents\\demo-app\\index.html", "preview": "C:\\Users\\me\\Documents\\demo-app\\index.html", "event": "PostToolUse", "tool": "Write"}
```

## Not events (on purpose)

Token usage, skills / mods lists and session titles are things the dashboard *asks* the harness for, not things that happen.
They will come from the adapter's provider part (step 5 of the restructure), not from this log.

## Changing the format

- Adding an optional field or a new kind: stays v0; old dashboards ignore it.
- Renaming or removing a field, or changing a meaning: new version (`v: 1`), and the server upgrades v0 lines when it reads them.
- Candidate names for v1, borrowed from open standards: `type` (ACP-style) instead of `kind`; `gen_ai.tool.name` for `tool`;
  `gen_ai.usage.input_tokens` / `output_tokens` if usage ever becomes an event.
