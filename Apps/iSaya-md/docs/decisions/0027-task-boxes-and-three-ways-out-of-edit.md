# 0027: Task boxes in the read view, and three ways out of Edit

Status: accepted
Date: 2026-12-17
Adds to: 0008 (explicit save; it stands, there is still no autosave), 0018 (comment anchors: one exception, below)

## Context
Ticking a task needed Edit, a click, a save and a way back. Leaving Edit after a change always took two steps: Save and then Done, or Done and then an answer in a popup.

## Decision
- A click on a task box in the read view flips its one character (`[ ]` and `[x]`) and saves at once, with Undo. The click is the explicit act 0008 asks for.
- It uses the conditional save on the version the box was drawn from: if the file changed on disk, nothing is written, the page shows the new version and says so. There is no new server route.
- Boxes stay marks in a read-only file, in the Peek card, and while a comment is being placed.
- Comments pinned to the ticked block stay on it: the tick also writes the block's new text into their anchors. This is the one exception to the rule of 0018 that only a person re-anchors a comment; here the block is known, not guessed, and the tick is the person's own act.
- Edit has three ways out: **Done** (Alt Enter) saves and closes, **Save** (Ctrl S) goes on editing, **Cancel** (Esc) closes without saving and offers Undo for 12 seconds.
- A Done that cannot save stays in Edit and says why.
- The Save, Discard, Stay popup stays where something else takes the page away, such as opening another file.

## Reasons and alternatives
Reason: one act per intention. Undo protects from a stray click or Esc without asking every time.

Alternatives considered:
- Enter for Done, Shift Enter for a new line. New lines are typed far more often, and Shift Enter already starts a new block.
- Ctrl Enter for Done. The editor already uses it for a blank line below.
- Cancel asks before it drops text. Safe, but again two steps.

## Consequences
- The app writes to a document on one more occasion: a ticked box.
- Undo after Cancel goes on from the version the edit was based on, so a change on disk in between is still noticed.
- Once Undo is gone, cancelled text is gone: after 12 seconds, or earlier when another Undo takes its place, such as a ticked box.
