# 0004: Follow iSaya Terminal's live design

> Superseded in part by 0005: the default tokens now come from isaya-core's `web/tokens.css`, not from `theme.css` `:root`, and no Terminal module is imported.

Status: accepted
Date: 2026-11-26

## Context
iSaya Terminal publishes its live design (which design, its 7 colour tokens, its background, and a morph schedule when it changes) through its `design_state` module. iSaya-md already follows it, so its colours morph in step with the Terminal. iSaya-db should look and change the same way. The values end up in CSS, the Terminal may not be installed or running, and this app is strictly read only.

## Decision
iSaya-db follows the Terminal's design as iSaya-md does: a small bridge imports only `design_state` from the Terminal's folder, the server answers `GET /api/design` (live state validated again, else the last good one, else the default), and the page polls it once a second and morphs its tokens and background on its own clock in 400 ms steps.

## Reasons and alternatives
- Same contract and same maths as iSaya-md, so both apps show the same colours at the same moment; the code is shared in spirit and copied, not imported, so neither app depends on the other.
- Only `design_state` is imported (iSaya-db has no file walk). `sys.path.append`, never insert, keeps this app's modules first; the module and its `paths` must come from the Terminal's folder; no bytecode is written there.
- `validate()` runs again on the server because the values reach CSS; the page sets them through `style` only.
- A separate `GET /api/design` route, not a field of `/api/tick`: the heartbeat stays small, and the design can be read and tested on its own.
- Not chosen: reading the Terminal's HTTP endpoint from the page (the Terminal sends no CORS headers, and the page talks only to its own server); copying the design into this app's settings (it would go stale).

## Consequences
- Without the Terminal the app runs with its own look (Vault Sphere tokens, its own background); `/api/status` says why in words, never with a path.
- Every colour of the page must stay a token from `theme.css` `:root` (a test checks), or a morph would leave it behind.
- The falling letters of the Matrix designs are not drawn, as in iSaya-md.
- No Terminal file is ever written.
