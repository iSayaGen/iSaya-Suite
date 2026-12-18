# 0007: Pins in one central store

Status: accepted
Date: 2026-11-05

## Context
Decision 0005 keeps comments out of the Markdown. iSaya Terminal keeps its pins in one file in its data folder, but that store cannot hold block anchors or states. Each app should work without the other.

## Decision
- iSaya-md keeps its pins in one central file in its own data folder, keyed by file path.
- Pin fields use the Terminal's field names, plus a block anchor and a state.
- When a file's path is gone, its pins look for the file by block content. Exactly one clear match re-attaches them. Otherwise they show as lost pins, with a way to attach them by hand.
- The app never drops pins.

## Reasons and alternatives
Reasons: repos stay clean, and each app stands alone.

Alternatives considered:
- A sidecar file next to each `.md`. This leaves untracked files in repos, and the sidecar is left behind when a file is moved outside the app.
- Sharing the Terminal's file. Its store strips the extra fields.

## Consequences
- The Terminal's previews show iSaya-md's pins only once it learns to read this store.
