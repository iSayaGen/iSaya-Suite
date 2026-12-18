# 0020: Remote images load after one click per file

Status: accepted
Date: 2026-12-10
Supersedes: 0009

## Context
Record 0009 let every remote `https:` image load as soon as a file was opened. Later the page also refused hosts on the local
network: loopback, the private IPv4 ranges, link-local and names without a dot. The page only sees a host's name, never the
address it resolves to. So a public name that answers with a local address (`192-168-178-1.nip.io`), a home-router name
(`fritz.box`), an mDNS name (`printer.local`) or a Tailscale address (`100.100.1.1`) still passed. A cloned README could make the
app send requests to the router or other devices on the local network just by being opened.

## Decision
- A remote image does not load until the reader clicks **Load remote images**. That button is on a line above the text, which
  appears only when the open file holds back at least one remote image. Mail apps work the same way.
- Until the click, each held image shows its placeholder: its alt text and its host as plain text, not a link. Badges usually sit
  inside a link, and a link inside a link breaks apart.
- The click counts for that file's path in this window only. It lasts until the window closes or reloads. Nothing is written to
  disk, so a file that changes later (a pull, a sync) is asked about again in the next window.
- The read view, Edit's live preview and the Peek card all follow the same choice. Both HTML nets check it: the renderer
  (`imageFor`) and the final net (`safe.final(html, {remote})`).
- The host checks stay, and they also apply after the click. They now also cover `100.64.0.0/10` and the names ending in
  `.local`, `.lan`, `.internal`, `.home.arpa` and `fritz.box`. `.box` as a whole stays allowed because it is also a public ending.
- 0009 still holds where this record says nothing else: `https:` only, no plain `http:`, `data:` or `srcset`, and the referrer
  is never sent.

## Reasons and alternatives
- A list of local name endings only stops the accidental cases. A name like `nip.io` can point anywhere, and only the reader's
  choice stops it.
- Resolving names on the server before an image loads was rejected. It would add a proxy for images, and the browser could still
  get a different answer when it resolves the name itself.
- Remembering the choice across restarts was rejected. A file allowed once could later gain new images without being asked.
- Keeping all remote images blocked was rejected. It is safe, but a README no longer looks like itself.

## Consequences
- Opening a file sends nothing to other servers. After the click, each image's host learns your IP address and the time, as
  under 0009.
- A README with badges needs one click per window before it looks like it does on GitHub.
- The Content-Security-Policy still allows `https:` images, because a loaded image needs it. The click is what decides.
