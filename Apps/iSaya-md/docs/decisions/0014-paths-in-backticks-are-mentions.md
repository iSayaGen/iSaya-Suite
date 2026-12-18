# 0014: Paths in backticks are mentions

Status: accepted
Date: 2026-11-13

## Context
Project files often name other files as a path in inline code, such as `` `design/notes.md` ``, instead of a Markdown or wiki link. The link finder skips inline code (so a link shown as an example is not followed), which leaves these paths unclickable and invisible on the Map.

## Decision
- A single-line code span whose trimmed text ends in `.md`, has no glob or URL characters and resolves to exactly one listed file is a **mention**.
- It resolves in this order: relative to the file's folder; an absolute path; then the `[[folder/name]]` rule (same folder, same project, unique anywhere). Ambiguous or missing paths are dropped, not stored.
- Mentions live in their own fields (`mentions`, `mentioned_by`). `links` and `backlinks` keep their meaning: resolved links only.
- In the read view a mention is clickable like a link and still looks like code. On the Map the open file's mentions get their own thin, faint solid line, drawn under the link arcs; a pair that also has a link draws only the link.

## Reasons and alternatives
Reasons: the files say "look there" in the way people actually write, and a weaker tie should look weaker. Separate fields keep every existing reader of links and backlinks unchanged.

Alternatives considered:
- Counting mentions as backlinks. A path in an example or a log line would look like a real link.
- Making every path-looking span clickable. Unlisted paths would point outside what the app may open.
- Showing ambiguous mentions with a chooser, as links do. Many short names (README, STATUS) would turn into noise.

## Consequences
- Parsing does a little more work per file.
- A path written in a code fence is never a mention.
