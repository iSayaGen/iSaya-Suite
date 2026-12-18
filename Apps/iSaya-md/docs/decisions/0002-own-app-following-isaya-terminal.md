# 0002: Its own app, opened from iSaya Terminal and following it

Status: accepted
Date: 2026-11-05

## Context
iSaya Terminal is the live dashboard of the iSaya ecosystem. iSaya-md is the place for the products of the work: the documents. The two could be one app or two. iSaya-md should also be shareable on its own one day.

## Decision
iSaya-md is a separate app with its own window and its own small local server. iSaya Terminal opens it. iSaya-md uses the Terminal's file walk rules from one shared module (`walk.py`) and follows the Terminal's live design: colour tokens, morph progress, colour scheme and the design itself.

## Reasons and alternatives
- Each app stays small and has one job; the Terminal does not grow a document editor.
- The shared walk module means both apps show the same files with the same safety rules (no secrets, no `.git`, no `node_modules`).
- Following the live design makes every iSaya window look like one system, also across screens.
- Considered: a panel inside the Terminal (no second window, but it crowds the dashboard and ties the release of both apps together).

## Consequences
- iSaya Terminal must offer the shared walk module and a way to read its live design state before the iSaya-md build.
- When the Terminal is not running, iSaya-md still works and keeps the last known design.
- The Map can show the Terminal's exact design only once the Terminal's design code is shared as a contract (each design places given points and can turn to face one). Until then, the Map draws its own sphere in the Terminal's colours.
- A user without iSaya Terminal needs a default design and the walk module bundled; to be settled when iSaya-md is shared on its own.
