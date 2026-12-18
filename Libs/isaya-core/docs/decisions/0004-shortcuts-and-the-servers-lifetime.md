# 0004: Shortcuts, one window, and a server that stops with it

Status: accepted
Date: 2026-12-16
Extends: 0003

## Context
The apps were opened from a console, from each other, or by a Claude Code hook, and their servers ran until Windows was shut down.
Three apps need the same things now: a shortcut, a second click that brings the window forward, an error a person can see, a server
that ends with its window, and a server that is replaced when its code is older. iSaya-db already had the last one.

## Decision
API 1.5, only additions (`Kit.alive` and `Kit.settle` are marked as going away):
- **`shortcuts`** writes real shortcut files through Windows' own interfaces. Ours means: it carries one of the apps' IDs. Ours are
  repaired where they are, under the name they have; another program's file is never touched; a taskbar pin is repaired but never
  made or deleted. They run `pythonw` of a Python outside any virtual environment.
- **`launchkit`**: `ready()` finds, starts or replaces the server by a fingerprint of the app's code and the core's, so a changed core
  counts too. Windows says whether a window is open, not a heartbeat. A named lock makes two quick clicks wait for each other.
- **`lifetime`**: every page has an id and says goodbye for itself. The server stops 5 seconds after the last goodbye. Without one it
  stops only after 30 minutes of silence and when Windows shows no window. Running work is finished first, and time the PC slept does
  not count. Only a server that a launcher started stops by itself.
- **`core_boot.report`** shows an error in a Windows message when a shortcut started the app. It is in the bootstrap because
  "the core is missing" is one of the errors.

- **`web/retry.js`**, loaded first by every page, and 128 waiting connections per server: every start is a cold one now, and a page
  whose files were partly turned away stayed dead.

## Reasons and alternatives
- Stopping on a missing heartbeat alone was rejected: Chrome slows the timers of a hidden window to one a minute, and sleep looks
  the same as a closed window.
- One flag "closed" for all pages was rejected: a pop-out's goodbye would stop the server under the main window.
- An installer program (.exe) was rejected: Python and Git are needed anyway, and Windows warns about unsigned programs.
- Making shortcuts with PowerShell was rejected: it cannot set the app ID, so a pinned icon and the window would be two buttons.
- Knowing our shortcuts by their name was rejected: people rename them, and another program may use the same name.

## Consequences
- A new app builds a `Kit` and a `Lifetime`, sends page ids, and gets a line in `windowid.APP_IDS` and `shortcuts.APPS`.
- A server from before this decision cannot be asked to stop, except iSaya-db's: it has to be ended once by hand.
- Windows decides whether a window may come to the front. A click on a shortcut is allowed to; a start from another app may only
  make the taskbar button blink.
