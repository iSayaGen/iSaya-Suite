# 0005: Comments as sidecar pins; sessions start by where the file lives

Status: accepted
Date: 2026-11-05

## Context
Users comment on a page and hand it to an AI coding harness ("finish this note", "answer these comments"). Comments must not dirty the Markdown (see 0001). The session must start in a folder where the agent finds the project's rules and state, and it should show up with the project's other sessions.

## Decision
Comments are pins stored in a sidecar file, never inside the `.md`, using iSaya Terminal's pin model. On Markdown a pin sits on a whole block; on HTML and images it marks a spot. "Hand to harness" opens a confirm panel (session folder with the reason, pins to include as ticks, an editable first prompt, auto-tick of pins the agent reports done) and starts the session in a workspace chosen by where the file lives:
- a file inside a project (its workspace or its code folder) → that project's workspace;
- a file in a shared folder that belongs to no project → a cross-project workspace;
- a note with a `project:` property → that project's workspace.

## Reasons and alternatives
- Files stay clean for git, other editors and agents.
- Block pins survive small edits better than character positions.
- Sessions always land where the project's AGENTS.md and STATUS.md are, so the agent has its context and the session is grouped with the project's others.
- Considered: inline comments in the Markdown (visible everywhere, but they pollute the file); choosing the folder by file type (simple, but wrong for shared files and code folders).

## Consequences
- Pins can lose their block when a file changes a lot; they then show as "detached" instead of disappearing.
- A project without a workspace makes the panel ask: create one, or pick a folder.
- Pin states (open → sent → done / needs you / to review) need a report from the agent; the first prompt asks it to answer per pin.
