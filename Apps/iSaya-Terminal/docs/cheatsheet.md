# The cheat sheet, format 1

Which commands each installed mod has, every option explained. The Mods panel shows it. One Markdown file per
harness, in the shared data folder (never in a repo): `<data>\harness\<harness>\cheatsheet.md`.

```markdown
## Timer (timer@kit)
<!-- iSaya: ai 1.0.0 1a2b3c4d5e6f -->
Counts down while you work.

| Command | What it does |
|---|---|
| `/timer` | shows the time left |
| `/timer status` | lists every timer |
| `/timer [8h \| 12h \| off]` | counts until the evening, for 8 or 12 hours, or stops |

Uninstall: `claude plugin uninstall timer@kit`

## When to use what
<!-- iSaya: timer@kit 1a2b3c4d5e6f -->
- Something is in the oven: `/timer 8h`
```

- **Heading:** `## <name> (<mod id>)`. The id is the harness's own (`name@marketplace` in Claude Code), without spaces.
- **Marker:** only on sections iSaya wrote: `ai`, the mod's version, a hash of the text below it.
  No marker, or a text that was changed since: the section is yours and is never touched again.
- **Table:** the command in backticks, then what it does. Options that do the same kind of thing share a row, at the end of the command:
  `[8h \| off]` when the command also works alone, `<on \| off>` when one is needed. The Mods panel shows them as small buttons, each
  copies the command with that option. An option that does something else has a row of its own. A `|` inside a cell is written `\|`.
- **Uninstall:** added by iSaya, from the harness, never by a model.
- **When to use what:** the last section, one line per mod: a situation, then the command. The marker names the lines iSaya wrote (mod id, hash
  of the line). A line you wrote or changed stays, and one you took out does not come back.
- **An uninstalled mod** leaves the file a minute later: section and line. If any of that is your own text, the Mods panel asks first.
  A mod that is only switched off stays.
- Everything else in the file is yours and stays as it is.

## What a section is made from

The same for every mod: after one yes, a small model reads what the mod says about itself (its `CHEATSHEET.md` when it has one, README,
skills, commands and code) and writes the section. iSaya keeps only plain text and only commands the mod really has.
