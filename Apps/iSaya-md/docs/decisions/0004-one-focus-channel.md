# 0004: One focus channel for every selection

Status: accepted
Date: 2026-11-05

## Context
Many parts of iSaya-md point at files: the open page, a lit source or project in the Tree, the search, quick open, the Pick up page. The Map must light the same files. Later, the iSaya Terminal sphere should be able to light them too.

## Decision
Every selection goes through one focus function. It sends one small focus state (open file, lit arm, search text, Pick up hover) to everyone listening. Today the Map listens; later the Terminal sphere can listen as well.

## Reasons and alternatives
- One path means every view behaves the same, and a new view only has to listen.
- Lighting files on the Terminal later needs no redesign, only a new listener and a way to send the state across apps.
- Considered: each view telling the Map directly (quick to start, but the views drift apart, and every new view or app needs new wiring).

## Consequences
- Views must not change the Map directly; they change the focus state.
- When the Terminal listens, its filters (which kinds of points are shown) and this focus (one lit selection) are separate layers: focus draws on top, even when its kind is filtered out. Between two focuses, the latest action wins, from either app.
- The focus state has to stay small and stable, because other apps will depend on it.
