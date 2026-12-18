# DESIGN.md: iSaya Terminal

The design system of iSaya Terminal. Read this before any UI work on the dashboard, a new design, or an HTML preview meant to look like iSaya.
Values come from `static/isaya.css` (`:root` = the default design, Vault Sphere) and `static/2-designs.js` (every design registers in `DESIGNS` there: `ORBS` for the Orb group, `CLOUD` for 3D Space and Matrix). If they change there, change them here.

## 1. Mood
A calm control room at night. Dark, quiet, precise; light comes from the data itself (particles, glows), never from decoration.
Think "instrument panel", not "game HUD". Nothing shouts; things breathe.

## 2. Colour (default design: Vault Sphere)
| Token | Value | Use |
|---|---|---|
| `--bg` | `#0a0a0b` | page background |
| `--panel` / `--panel2` | `#101012` / `#151518` | cards, popups, drawers / inner wells, board columns, idle tags |
| `--line` / `--line2` | `#232327` / `#2e2e33` | separators, card borders / control borders, bar tracks |
| `--ink` | `#ecebe8` | main text |
| `--muted` / `--dim` | `#8b8a86` / `#5d5c59` | secondary text / hints, timestamps, empty states |
| `--accent` | `#ff5a2c` | ember orange: the one strong colour (title word, hover, focus, active, done segments, popup headings) |
| `--accent2` | `#ff8a4c` | second voice: in-progress segments. In other designs it is a contrast hue or a light tint of the accent, not always "softer orange" |
| `--blue` `--green` `--yellow` `--violet` `--rose` | `#4aa3ff` `#3ccf8e` `#ffc93c` `#b48cff` `#ff5c8a` | meaning only: skills/read, working/memory, needs-you/mods, commands/server, errors |

Vault item colours (Vault Sphere): file `#ff5a2c`, skill `#4aa3ff`, mod `#ffc93c`, memory `#3ccf8e`, project `#ecebe8`. Every design has its own five.
Background: `--bg` + a soft accent glow at 50% 45% (6 %) + a white dot grid (3.5 %) every 18 px. Other designs bring their own dark radial gradient.
Rules:
- One accent per screen; status colours carry meaning and are never decoration. Status tags tint their colour at 12 %.
- Always use the CSS variables, never hard-coded hex, so every design (and a design journey's morph) re-themes everything.
- Glows use the accent at low alpha (soft 25-35 %, strong 45 %). Write new ones from the accent (`color-mix(in srgb, var(--accent) 30%, transparent)`); the older `rgba(255,90,44,…)` ones stay orange in every design.
- One exception to tokens only: the app icon (`icon.svg`: header logo, favicon) keeps its own fixed warm gradient in every design (ecosystem decision 0008).
- Text on an accent fill uses `var(--bg)`, not `#fff`: some designs have very light accents (Seed, Dice, Code Knot).

## 3. Type
- `--mono` JetBrains Mono (400, 600): labels, headings, numbers, code, buttons, chips.
- `--sans` Space Grotesk (400, 700): body text 13 px / 1.45 (rows 11.5-12 px); the title 700, 26 px, second word in accent.
- Panel headings: mono 600, 12.5 px, UPPERCASE, letter-spacing .18em, ink.
- Popup and toast headings: mono 600, 11 px, UPPERCASE, .14-.16em, accent.
- Labels and buttons: mono 600, 10.5 px, UPPERCASE, .1em. Chips and tags: mono 600, 9.5 px.
- Numbers that matter are **bold ink** (or accent); their unit/explanation is muted.
- Load only these two families.

## 4. Components
- Panel: an open section, not a box: padding 12/14, a 1 px `--line` line below; header `.ph` (icon + heading + meta + – / Expand buttons). Expanded = drawer: full height, slides in from its side, `--panel` fill, 1 px `--line2` edge, padding 18/22.
- Card (`.sess`, `.card`, `.bd-c`): `--panel`, 1 px `--line` border, radius 6 (`.bd-c` 5); hover or selected = border turns `--accent`. Extra buttons appear on hover only.
- Button (`.btn`): transparent, 1 px `--line2`, radius 4; hover / `.on` = accent.
- Chips (`.fchip`): mono, small, pill; `.on` = accent.
- Status tag (`.tag`): working green, waiting yellow, idle muted on `--panel2`; radius 3.
- Sessions list: sessions used in the last 48 h (and pinned, selected, working) are grouped by project. Older ones sit
  behind one bar (`.oldhead`, a small card: "Older than 48 h · n", ▸ Show / ▴ Fold); open, they follow as one list by last
  use, newest first, with a day line (`.sday`) where the date changes and the group as a small tag beside the title (`.og`).
  The open bar sticks to the top of the panel while you scroll, so Fold is always one click; a Fold link also ends the list.
  Expanded, a "Now" block (`.sgrp.snow`, muted label, a `--line` rule `.snowend` below) comes first: every session that works,
  needs you or finished in the last 3 min, from all groups, with its group tag (`.og`) and a steady order (group, then title), so a
  long group never hides another group's live session; a just-finished card's tag reads "finished". The groups below hold the rest.
- Progress bar (`.bar`): 4 px segments, 2 px gaps; completed = accent, in progress = accent2, blinking (1.2 s) only while the session works (`.bar.still` when idle).
- Popup (`popup()`): centred, top 9vh, width 640 px (`.wide` 1180 px), radius 12, `--line2` border, 8 px blur, deep shadow; closes with ✕, Esc, or a click outside. Switching inside an open popup changes only its content (no new entry animation).
- Toasts (top centre, `--panel`, radius 6, glow): task finished = accent border, 7 s, one short confetti fall in the design's colours; needs you = yellow border and glow, 12 s, click opens the session.
- Note (`note()`): small accent-filled label at the bottom centre, radius 4, 2.6 s.
- Undo bar: bottom centre, accent border, 6 s. It shows after the change is saved (never a delayed delete); where a panel deletes things (Later), a lasting Undo button sits in its footer, dimmed when there is nothing to bring back.
- Toggle (`.tog`): 28 x 16 pill; on = green.
- Ring buttons (`.rb`): round, around the stage, with counts; `.hot` glows when that kind of event fires. App buttons (`.rb.app`, ring switch in the top bar): same size as the tool buttons, accent icon, a short name label instead of a count, evenly over an arc centred at the top that grows 60° per app (two apps: top left and top right), at most the tool buttons' arc; dimmed (`.off`) when the app is not installed.
- iSaya-md's comments in `.md` previews (read only, decision 0014): iSaya-md's own look, from the shared tokens. `📍n` pills
  (`.mdpin`) in the left margin beside the block, several on one block one under the other, so the text stays centred; colour by
  state as in iSaya-md (open `--yellow`, sent `--violet`, to review and needs you `--rose`, done `--green` at 70 %); the text on hover,
  iSaya-md's card (`.mdcmt`: who line, state chip `.pst`, text, Agent line) on click; detached comments in a dashed box above the
  text (`.mdaway`). On the `.md` row: a `💬 n` pill (`.mdcnt`), yellow when one needs you. The Terminal's own round 📍 pins stay for
  HTML and images.
- Empty state: `.empty`, dim 12 px, one sentence that says what will appear here and how to make it appear.

## 5. Designs and morphing
- 36 designs in three groups of 12: **Orb** (`ORBS`, drawn by the Orb renderer), **3D Space** and **Matrix** (both `CLOUD`, the shared point engine; Matrix entries have `group: "matrix"` and draw letters: code rain behind, flying letters on the shape, both switchable).
- A design changes only 7 tokens: `--bg`, `--panel`, `--panel2`, `--line`, `--line2`, `--accent`, `--accent2`, plus its body background. `--ink`, `--muted`, `--dim` and the status colours never change, so their meaning holds everywhere. The Vault Sphere sets none: its colours are the `:root` defaults.
- Morph: progress eased with smoothstep; the 7 tokens are mixed every 400 ms; the new background fades in over the old; points blend with a small stagger so the change ripples. Quick morph (M) = 4 s.
- Design journey: stay, then morph into the next picked design (or a random one of the same group); a journey never leaves its group. Default stay 20 min / morph 5 min; recommended stay 2 or 5 min with a 15 s morph.
- Colour schemes (Spectrum, Aurora, Sunset, Pastel, Negative) recolour the 3D points only, never the UI tokens.

## 6. Motion (learned the hard way)
- Slow and calm. If in doubt, halve the speed. Event Horizon and Tesseract were too fast twice.
- Round drifting dots (`flow`), never warp streaks or "hedgehog spikes".
- Neighbouring points move together (smooth fields); nothing jitters or shakes.
- Live, moving previews, not screenshots.
- Panels: fold out .22 s ease-in, columns glide .52 s ease in-out, the picture settles .45 s; the picture stays still while panels move. Drawers slide in .38 s.
- Small UI: hover .15-.2 s; popups and toasts appear in .25-.3 s (fade + 4 px drop).

## 7. Missing-screens checklist (every new panel or popup)
1. Empty: what appears here, and how to get it.
2. Loading / server offline: say what failed and give the one command that fixes it.
3. Error: show it (health badge), offer "Copy for agent".
4. Destructive actions: save at once and offer undo (6 s bar) instead of a confirm dialog; typed confirm only for something irreversible.
5. Narrow window: the layout stacks; nothing scrolls sideways.

## 8. Do / don't
- Do: mono labels, generous dark space, one accent, meaning-coded colours, hover-revealed controls.
- Don't: purple gradients, serif-by-default "AI look", emoji as decoration (they are fine as tiny functional marks: ★ 📍 ✎), fast spins, flashing.
- Don't: hard-code colours in new CSS (glows, white on accent); every colour goes through a token.
