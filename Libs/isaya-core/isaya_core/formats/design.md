# design state, format 1

Which design iSaya Terminal shows, its colours and any morph, for other iSaya apps to follow.

- **Where:** live from the running Terminal, `GET http://127.0.0.1:8765/design` (404 until the first publish; no CORS
  headers, so a page asks its own app's server). Saved as `design.json` in the Terminal's data folder.
- **Format number:** `"v": 1`.
- **Who writes:** only the Terminal. Its page publishes with `POST /design` (page token, same origin); its server
  validates the body and writes `design.json` whole (temp file, then replace).
- **Who reads:** iSaya-db and other apps, through `isaya_core.design.read(url, timeout, path)`: the live state, else the
  saved file with `live: false`, else `None`. A server that does not answer within `timeout` (0.3 s) counts as off.
  An app with no state at all shows `isaya_core.design.DEFAULT` (it carries `"default": true`).

## Fields

| Field | Type | Meaning |
|---|---|---|
| `v` | int | Format number: `1`. |
| `design` | object | `id` (slug), `name` (1–64 characters, no control characters, no `<` `>`), `group` (slug). During a morph: the design it leaves. |
| `scheme` | object or null | `id` (slug) and `stops` (at most 16 colours). `null`: the design's own colours. |
| `tokens` | object | Exactly `bg`, `panel`, `panel2`, `line`, `line2`, `accent`, `accent2`, each `#rrggbb` in lower case. |
| `background` | string | A CSS value, 1–1000 characters of `A-Z a-z 0-9 space # % . , ( ) / _ -`, and never `url`. |
| `morph` | object or null | `to` (the same four fields: `design`, `scheme`, `tokens`, `background`), `start` (ms since 1970, > 0), `duration` (ms, > 0, at most one day), `ease` (`"smoothstep"`). On a read also `progress` (0 to 1, linear). |
| `journey` | object | Optional, saved and published only: the whole design journey (below). A read never returns it. |
| `updated` | number | When the page last published, ms since 1970 (optional). |
| `live` | bool | On a read only: true when a Terminal window polled in the last 90 seconds. |

A slug is a letter or digit, then up to 63 of `A-Z a-z 0-9 _ -`. Colours and `background` reach CSS, so anything else is refused
(`isaya_core.design.validate()` raises `ValueError`).

## Morph at a moment

`k = clamp((now - start) / duration, 0, 1)`, `eased = k * k * (3 - 2 * k)`. Each token channel is
`int(a + (b - a) * eased)`. At `k = 1` the state is `to` with `morph: null`, and it holds there until the next publish, or until the journey's next step
(`isaya_core.design.current(record, now)`).

## Journey (added in isaya-core 1.6)

| Field | Meaning |
|---|---|
| `designs` | 2 to 64 entries, each with `design`, `scheme`, `tokens`, `background` as above. No design id twice. |
| `at` | Which entry the journey starts on (0-based). |
| `hold`, `blend` | How long a design stays and how long a change takes, ms. `hold` up to a week, `blend` up to a day, both > 0. |
| `start` | When the first stay begins, ms since 1970. It moves only when the user changes something. |
| `mode` | `"order"` (the list, round and round) or `"random"`. |
| `seed` | Whole number, 0 to 2147483645. |

With `n = max(0, floor((now - start) / (hold + blend)))`, the reader shows entry `item(n)`, and the change to
`item(n + 1)` starts at `start + n * (hold + blend) + hold`. `isaya_core.design.current()` returns exactly that as `design`,
`scheme`, `tokens`, `background` and `morph`, so a reader that uses it needs nothing else. It takes no longer after years.

One exception: a top-level `morph` that ends at or before `start` (`morph.start + morph.duration <= start`) counts until
`start`. So a quick change can lead into the journey that follows it.

`item(n)`, with `count` entries: in `order` mode, or when `count` is 2, `(at + n) % count`. In `random` mode, round
`r = n // count`, `item(n) = order(r)[n % count]`:

- `shuffle(r)`: `x = 1 + (seed + (r % 2147483646) * 1000003) % 2147483646`; step `x = x * 48271 % 2147483647` four times;
  then for `i` from `count - 1` down to 1: step `x`, swap places `i` and `x % (i + 1)` in the list `0 .. count - 1`.
- `order(0)`: `shuffle(0)`, with `at` swapped to the front.
- `order(r)`, `r > 0`: `shuffle(r)`; when it starts with the last entry of `order(r - 1)`, swap its first two.
  That swap never moves a round's last entry, so only `order(0)` or `shuffle(r - 1)` is needed.

`tests/journey-vectors.json` holds shared examples; every implementation must give their answers.

## Rules for readers

- Readers ignore unknown fields; `validate()` keeps only the fields above.
- A saved file that is not JSON or fails validation counts as no state (`None`); it is never changed by a reader.
- Removing or changing a field raises `v`; adding one does not.
