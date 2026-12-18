# 0013: Pick up boxes and Backlog project cards fold

Status: accepted
Date: 2026-11-13

## Context
Pick up shows up to six boxes, and the Backlog (decision 0011) can hold many files from many projects as one flat list. A long list pushes the other boxes out of sight, and a project with several waiting files cannot be told from several projects with one each.

## Decision
- The Backlog is grouped by project: one card per project, with the project name and a count pill (accent colour when the card has more than one file). A file from another source is grouped under that source's label; a file with neither goes under "Notes", always last. Most files first, then by name. The other boxes are not grouped.
- The cards stand in two fixed columns (one on a narrow window), dealt left, right, left, right, so folding a card moves only the cards under it.
- Every box and every project card folds. The whole top bar is one button with `aria-expanded`; the box's description stays in the bar and a folded box keeps its coloured top edge and its count. A folded body is `inert` and exactly 0 high.
- The fold state is remembered between visits in `localStorage` (`isaya-md-pickup-fold`), read and written inside try/catch. The page works without it.
- Folding changes nothing on the Map: the listed files keep their glow. A folded card that gains a file shows its new count and does not unfold itself.

## Reasons and alternatives
Reasons: a person can shrink what is not needed today and still see the counts, and the project cards show where the waiting work is. The state is a per-person view setting, so it belongs in the browser, like the "open after a break" setting.

Alternatives considered:
- Folding only the Backlog. The other boxes can be long too, and one behaviour is easier to learn.
- Hiding the description while folded. The description says what the box is, and the folded bar would then read as a bare number.
- A masonry layout for the cards. Cards would jump between columns when one folds.

## Consequences
- The state lives in one browser; another browser or window starts with everything open.
- The row meta inside a card no longer repeats the project.
