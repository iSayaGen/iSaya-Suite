# 0023: SVG images and raw headings in the read view

Status: accepted
Date: 2026-12-10

## Context
Many READMEs open with raw HTML: a centred `<h1 align="center">` and a logo as `<img src="icon.svg">`. The read view dropped
both. The raw HTML net had no `h1`–`h6`, and `/api/asset` served only png, jpg, gif and webp, because an SVG can carry scripts.

An SVG shown in an `<img>` is safe: browsers run no scripts in it and load nothing outside it. The danger is the same file
opened as a page (a new tab, or its address typed in). That request comes from this server's own origin, so a script in the
SVG could read the page's token and save over real files. The page's own Content-Security-Policy allows scripts from this
origin, so it does not stop that.

## Decision
- `/api/asset` serves `.svg` as `image/svg+xml`, with the same path, size and `Sec-Fetch-Site` checks as the other images.
- An SVG is served only when the browser loads it as an image (`Sec-Fetch-Dest: image`). A new tab, a typed address or a
  missing header gets the same 403 as any refused path.
- Every SVG this server sends gets its own Content-Security-Policy: `default-src 'none'; style-src 'unsafe-inline'; sandbox`.
  `sandbox` gives the file an opaque origin and no scripts, even if it is opened as a page. This also covers the app's own
  icon, so there is one rule for all SVG.
- Inline `<svg>` in a Markdown file stays banned in both HTML nets.
- Raw `<h1>`–`<h6>` pass the raw net. `align` was already allowed; `class`, `style` and `data-*` are still stripped.
- Raw headings get no `data-slug`, so they are not in the outline and `[[file#heading]]` cannot point at them. This matches
  the server, which reads only Markdown headings.
- Remote images are unchanged: they load after one click per file (0020).

## Reasons and alternatives
- This is modelled on how GitHub shows READMEs: raw headings with `align` pass, and repository SVGs come from a separate
  domain with a strict CSP. A second domain is not practical for a local app on one port; `sandbox` gives the same
  isolation, and the `Sec-Fetch-Dest` check means the sandbox is never the only guard.
- Turning SVG into PNG on the server was rejected: it needs a renderer the app does not have.
- Inline `<svg>` was rejected: it would run inside the page itself, where only DOMPurify would stand in the way.

## Consequences
- README logos and centred titles look as they do on GitHub.
- "Open image in new tab" on an SVG shows a 403 instead of the picture.
- A browser that sends no `Sec-Fetch-Dest` shows no SVG images. Current Chromium, Firefox and Safari send it.
