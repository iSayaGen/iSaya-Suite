# 0006: Standard library and one bundled editor

Status: accepted
Date: 2026-11-05

## Context
The app runs next to iSaya Terminal, which has no build step. CodeMirror 6 must be bundled, because a CDN would break offline use.

## Decision
- Python 3.11 standard library only at run time.
- App code is vanilla JS as ES modules, with no build step.
- CodeMirror, Lezer and DOMPurify are pre-built with esbuild into one pinned, committed file.
- Fonts are bundled.
- npm is used only to rebuild the bundle.
- One Markdown parser (Lezer) serves the read view, the editor and pin blocks.
- Front matter is read with a small, documented YAML subset. Anything outside that subset is shown as raw text and is never rewritten.

## Reasons and alternatives
Reasons: one command to run, works offline, a strict Content-Security-Policy, and three views that agree on where a block starts.

Alternatives considered:
- A CDN, which breaks offline use.
- markdown-it for reading plus Lezer for editing, which gives two renderers that disagree on callouts, tables and links.
- A YAML package, which would be the first run-time dependency.

## Consequences
- Bundle updates are a deliberate rebuild.
- The read view needs its own small HTML output built from the parse tree.
