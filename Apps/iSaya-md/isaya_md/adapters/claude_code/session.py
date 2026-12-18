"""Starts a Claude Code session from outside, through the desktop app's own link.

claude://code/new?folder=<folder>&q=<prompt> opens a real session composer in that folder with the prompt filled in. The person
confirms the folder and presses Enter: no link can send a prompt by itself. `folder` comes first, so a link that gets cut can
never lose it. The link is opened without a shell, and every value is quoted, so nothing in a prompt can become a command.

A prompt is never shortened. When the link cannot carry it, or cannot be opened, the answer is `fallback` with the reason, and
the person starts the session themselves.
"""
import ntpath
import os
import urllib.parse

try:
    import winreg
except ImportError:
    winreg = None

MAX_PROMPT = 14_000  # UTF-16 units, as JavaScript counts a string; the app trims what is above about 14,300 without a word
MAX_LINK = 24_000  # bytes; the app trims what is above about 26,600


def link(folder, prompt):
    """The claude:// link that opens a new Claude Code session in `folder` with `prompt` typed in."""
    quote = urllib.parse.quote
    return f"claude://code/new?folder={quote(folder, safe='')}&q={quote(prompt, safe='')}"


def is_local(folder):
    """A full path on a drive letter that is a folder. A network path is refused before anything touches it."""
    return ntpath.isabs(folder) and ntpath.splitdrive(folder)[0].endswith(":") and os.path.isdir(folder)


def units(text):
    """The length of this text in UTF-16 units: an emoji is two."""
    return len(text.encode("utf-16-le", "surrogatepass")) // 2


def has_handler():
    """True when Windows knows what to do with a claude:// link. The app registers it again at each start."""
    if winreg is None:
        return False
    try:
        with winreg.OpenKey(winreg.HKEY_CLASSES_ROOT, r"claude\shell\open\command"):
            return True
    except OSError:
        return False


def _open(target):
    os.startfile(target)  # no shell, and no command line to build


def _fallback(reason):
    return {"mode": "fallback", "reason": reason}


def start_session(folder, prompt, name=None, opener=None, handler=None):
    """{"mode": "desktop_prefilled" | "fallback", "reason": str | None}. desktop_prefilled only says it was handed to the app.

    name: the desktop link has no place for one, and the app titles the session itself. It is here for other routes."""
    if not is_local(folder):
        return _fallback("The session folder is not a local folder.")
    if units(prompt) > MAX_PROMPT:
        return _fallback(f"This prompt has {units(prompt):,} characters. A link carries {MAX_PROMPT:,}, and it is never shortened.")
    try:
        target = link(folder, prompt)
    except ValueError:  # text that is not valid Unicode
        return _fallback("This prompt cannot be put in a link.")
    if len(target.encode("ascii")) > MAX_LINK:
        return _fallback(f"This prompt makes a link longer than {MAX_LINK:,} bytes, and it is never shortened.")
    if not (handler or has_handler)():
        return _fallback("The Claude desktop app does not seem to be installed.")
    try:
        (opener or _open)(target)
    except (OSError, AttributeError, ValueError) as e:  # AttributeError: no os.startfile on this system
        return _fallback(f"The link could not be opened ({e.__class__.__name__}).")
    return {"mode": "desktop_prefilled", "reason": None}
