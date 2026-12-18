# 0009: The live design state is a schedule, not a stream of frames

Status: accepted; partly superseded by 0020 (one step ahead, holding on it, the restarted wait)
Date: 2026-11-05

## Context
Other iSaya apps follow the Terminal's look: its 7 tokens, morph progress, colour scheme and design. All of that existed only
inside the page's JavaScript. The journey clock runs inside the render loop, and the render loop runs on `requestAnimationFrame`,
which stops when the window cannot be seen. In a test, a page in a hidden pane got 0 frames while `document.hidden` still said
false. The moment another app is in front of the Terminal is exactly when following matters most.

## Decision
- The page publishes only when something changes: the design, its colours, and the one next morph with its start and length.
- The server works out progress and the mixed tokens from the clock at each read (`design_state.current`). Nothing runs per frame.
- `GET /design` reads the state and `POST /design` publishes it. `DATA/design.json` keeps the last state, so an app can show the
  last design while the Terminal is off. `design_state.read()` wraps both for Python apps. Contract: `docs/design-state.md`.
- Only one step is published ahead. When a morph is over, readers hold on its target until the next publish.
- A hidden page never publishes, and a page takes the state back when it becomes visible.
- No CORS. An app's page asks its own server, so the rule "only the dashboard's own page may talk to this server from a browser"
  stays as it is.

## Reasons and alternatives
- Pushing progress and tokens every 400 ms was rejected: it stops exactly when the window is covered, and a slowed hidden timer
  would skip whole 15 second morphs.
- Chrome flags that keep a hidden window rendering were rejected: the dashboard idles when hidden on purpose, and full rendering
  costs CPU all day.
- A file as the only channel was rejected: on Windows a replace can fail while a reader has the file open. The file is the
  fallback, not the live path.
- Publishing a whole journey ahead was rejected: a hidden page restarts its wait when it wakes, so readers would drift from the Terminal.

## Consequences
- During a long hidden stretch, other apps finish the scheduled morph and then stay on that design until the Terminal is seen
  again. Keeping a journey running while hidden would change the Terminal's own behaviour; that is a separate choice.
- Mid-morph tokens from the server are exact, while the page's own colours step every 400 ms, so the two can differ slightly.
- The server has one small piece of design logic (a colour mix). The page's `mixRGB` and `design_state._mix` must agree.
