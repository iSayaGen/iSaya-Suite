# 0017: No app-folder guard for the event log

Status: accepted (supersedes two points of 0016: the `events.append()` guard and the note about isaya-core's fallback)
Date: 2026-12-10

## Context
0016 made `events.append()` write nothing while the data folder resolved to the app folder, because isaya-core still
fell back to it until the data folder existed. isaya-core has dropped that fallback: data is `$ISAYA_HOME`, else
`%APPDATA%\iSaya`, else none (APPDATA unset).

## Decision
- Remove the guard. Data stays out of the app folder because the folder rule never points there.
- With no data folder, `events` still imports and writes nothing: a hook must never break a session.

## Consequences
- An `ISAYA_HOME` set to the app folder is taken as it is, like any other override.
