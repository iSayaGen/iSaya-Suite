# iSaya design state, v1

The contract between iSaya Terminal and other iSaya apps that follow its look: which design is showing, its colours, and any
morph. Checked in code by `isaya_core.design.validate()` (isaya-core, the shared iSaya library), tested in `tests/test_design_state.py`.

The Terminal's page publishes a **schedule**, only when something changes, and with a design journey the whole journey. Which
design shows, progress and the mixed tokens are worked out from the clock at each read, so they stay right while the Terminal's
window is hidden or closed. Why: decisions 0009 and 0020.

## Reading it

From Python (an app's own server), through isaya-core:

```python
from isaya_core import design
state = design.read(path=terminal_data / "design.json")  # None if the Terminal has never published. Never raises.
```

`read()` asks the running Terminal. If it is off, it uses the last saved state with `live: false`.
Other languages: `GET http://127.0.0.1:8765/design` (404 until the first publish), else the file `DATA/design.json`.

**A browser page cannot read it directly.** The server sends no CORS headers, on purpose: an app's page asks that app's own
server, and that server calls `read()`. Polling once a second is enough, because a morph can be followed on your own clock (below).

## Fields

```json
{
  "v": 1,
  "design": {"id": "helix", "name": "Double Helix", "group": "space"},
  "scheme": {"id": "aurora", "stops": ["#00ffa3", "#00e5ff"]},
  "tokens": {"bg": "#020c09", "panel": "#061410", "panel2": "#0a1c16", "line": "#13302a", "line2": "#1d473d", "accent": "#2de2a6", "accent2": "#9dff57"},
  "background": "radial-gradient(circle,#04241c,#010806)",
  "morph": {
    "to": {"design": {}, "scheme": null, "tokens": {}, "background": ""},
    "start": 1790000000000, "duration": 15000, "ease": "smoothstep", "progress": 0.4
  },
  "updated": 1790000000000,
  "live": true
}
```

| Field | Meaning |
|---|---|
| `design` | The design showing now: `id`, display `name`, `group` (`orb`, `space` or `matrix`). During a morph this is the design it leaves. |
| `scheme` | The colour scheme, or `null` for the design's own colours. `stops` are its colours in order; `negative` has none (every colour turned to its opposite hue). A scheme recolours the 3D points only, never the tokens. |
| `tokens` | All 7 UI colours as `#rrggbb`, mixed for this moment during a morph. A design that sets none has the `:root` defaults. `--ink`, `--muted`, `--dim` and the status colours never change, so they are not here. |
| `background` | The design's body background, as a CSS value. |
| `morph` | `null`, or the running or next morph. `to` has the same four fields as above. |
| `morph.start`, `morph.duration` | Milliseconds since 1970, and milliseconds. A `start` in the future means the morph is scheduled and `progress` is 0. |
| `morph.progress` | 0 to 1, linear, at the moment of the read. |
| `journey` | Only in what the page publishes and in `design.json`, never in an answer: the designs with their colours, the times, the mode and a seed. Fields and arithmetic: isaya-core's `formats/design.md`. |
| `updated` | When the page last published, in milliseconds since 1970. |
| `live` | True when a Terminal window has polled in the last 90 seconds. |

## Following a morph

For smooth motion, use your own clock instead of asking more often:

```
k = clamp((now - start) / duration, 0, 1)
eased = k * k * (3 - 2 * k)
```

Mix the tokens by `eased`, and fade `background` and shapes to `to` by `eased`, as the Terminal does.

**Seen late.** A change that is already under way when a page first sees it (the M key) can start from the colours that page shows
instead of jumping to the mixed ones; it still ends at `start + duration`. iSaya md and iSaya db do this.

**Stop at the target.** When `k` reaches 1, hold on `to` until the next answer, and never guess the step after it. The next
answer already has the following step when a journey runs, also while the Terminal is closed.

## The journey

The page publishes the whole journey (`designJourney` in `4-engine.js`): the picked designs in order, or with fewer than two
picked, every design of the group in shuffled rounds (`mode: "random"`). Its `start` moves only when the user changes something
(design, colour scheme, picks, times, journey on or off, the M key), so opening, hiding or waking the Terminal changes nothing.
The M key never jumps back: pressed during its own change it runs one more afterwards, and during a slow journey change it finishes
that one on its own 4 s scale from where it is (published as the same morph with an earlier `start`).
The page works out the same position itself with `static/journey.js`; the core's `tests/journey-vectors.json` keeps the two equal.
Without a journey the old rule holds: one morph ahead, then hold on its target.

## Who writes

Only the Terminal's page publishes, with `POST /design` (per-run page token, same `Origin` as all POSTs). Only the server writes
`DATA/design.json`. Values are validated strictly, because other apps put them into CSS: ids are slugs, colours are `#rrggbb`,
`background` allows no `;`, `:`, braces, quotes or `url`.

If two dashboard pages are open, the last visible one to change something wins. A hidden page never publishes, and a page takes
the state back when it becomes visible.

## Changing this format

Add fields freely; readers ignore what they do not know. Removing or changing a field raises `v`.
