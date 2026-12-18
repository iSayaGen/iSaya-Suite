# 0014: iSaya-md's comments show in .md previews, read only, placed by the core

Status: accepted
Date: 2026-12-08
Extends: 0013

## Context
iSaya-md keeps comments on blocks of Markdown files; each has a state (open, sent, needs you, to review, done). The Terminal's own
pins sit on a spot of an HTML page or an image and never existed on `.md` files. The person wants to see iSaya-md's comments where
they look at a `.md` file in Previews, without the text leaving the centre, and without a second place that changes them.

## Decision
- **Read only.** The comments are isaya-core's data (`comments.json`, `isaya_core.comments`). The server reads them with
  `comments.Reader`: no lock, nothing created, renamed or written. They show also when iSaya-md is not installed.
- **Routes:** `GET /md/counts` (`{pid: {n, needs}}` for listed `.md` files with unfinished comments) and `GET /md/comments?id=<pid>`
  (`{pins, why}` of one listed, viewable `.md` file). A file is named by its preview id, never by a path.
- **The same blocks:** a `.md` preview is split into blocks by the core's parser (`/core/isaya-blocks.js`); each block is drawn by the
  Terminal's own small renderer inside its numbered wrapper, and comments are placed with the core's comment logic, the same as in
  iSaya-md. Comment and reference blocks show nothing.
- **The look** (option B of the mockup): small numbered marks (`📍n`) in the left margin beside the block, several on one block one
  under the other; the text stays centred. A mark's text on hover, iSaya-md's card on click (who line, state chip, the text, the
  agent's report or question). Every state shows, in iSaya-md's colours (open yellow, sent violet, to review and needs you rose, done
  green and dimmed). Comments whose block cannot be found are listed above the text. A `💬 n` count on the `.md` row, yellow when a
  comment needs the person, beside the source label. No new design: shapes, colours and words are iSaya-md's, from the shared tokens.
- "Open in iSaya-md" in the preview's tool line is where comments are answered, changed or ticked.

## Reasons and alternatives
- A side list beside the text was rejected by the person: it moves the text out of the centre.
- Only a count was too little: a quick look at what a comment says should not need the other app.
- Running iSaya-md's own modules from its repo (an earlier attempt) was replaced by the core's bundle: the parser and the comment
  logic are shared code now, and the Terminal does not depend on iSaya-md being installed.
- Writing comments from the Terminal was left out: one writer is simpler and safer.

## Consequences
- The page needs the core's bundle; without it the preview is drawn whole as before and the comments are listed unplaced.
- The Terminal's renderer still draws a block its own way (simpler than iSaya-md's); only the block borders are shared.
