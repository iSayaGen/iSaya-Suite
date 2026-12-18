# 0009: Remote images load

Status: superseded by 0020 (remote images load after one click per file)
Date: 2026-11-05

## Context
A README should look in the read view as it does on GitHub, with its logos, screenshots and badges. Until now remote images were blocked, which kept every request on this computer but left placeholders where the pictures belong.

## Decision
- Images on `https:` addresses load in the read view, badges included. There is no special case for any host.
- Plain `http:` and loopback addresses do not load. They keep the placeholder with a link.
- `data:` images, `srcset` and scripts stay refused.

## Reasons and alternatives
Reasons: the document is shown accurately, and the token is protected by the sanitiser and the Content-Security-Policy regardless of where an image comes from. Plain `http:` stays out because the page runs on 127.0.0.1, so an `http://127.0.0.1:<port>/` image in a Markdown file would make the browser call other local apps.

Alternatives considered:
- Keep blocking. It sends nothing out, but a README no longer looks like itself.
- A per-file button to load images. It keeps the choice with the reader, at the cost of one more step on every file, and most files are the reader's own.

## Consequences
- Opening a file can tell an image's host your IP address and the time.
- The referrer is never sent, so the host does not learn which file was open.
