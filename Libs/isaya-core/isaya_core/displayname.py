r"""The person's display name: every app shows "<name> Terminal" instead of "iSaya Terminal" (decision 0005).

One small file in the shared data folder, `profile.json` (format: formats/profile.md), so the name is the same on every device.

  name()                   the display name, or "" when none is set. Never raises: a page always has a title
  asked()                  True once the question was answered (also with "keep iSaya"), or when it cannot be answered now
                           (no data folder, a file that cannot be read or that a newer core wrote). Never raises
  save(text)               checks and saves the name; "" keeps the brand. Returns the saved name
  clean(text)              the name as it is saved, or ValueError with a sentence for the person
  app_name("iSaya-md")     "Nova md", or "iSaya md" without a name
  fill(page, "iSaya-md")   a served page (bytes) with the slot __ISAYA_NAME__ filled in, escaped for HTML

Only what a person sees as the title changes: window titles and page headers. The brand stays in ids, folders, shortcuts, READMEs and
in every sentence that says what to open from the Start menu.
"""
import json
import unicodedata
from html import escape
from pathlib import Path

from . import places, store

NAME = "profile.json"
LOCK = "profile.lock"
FORMAT = 1
BRAND = "iSaya"
MAX = 24  # characters; the headers stay on one line
SLOT = b"__ISAYA_NAME__"


def _folder(folder=None):
    return places.data_folder() if folder is None else Path(folder)


def clean(text):
    """The name as it is saved: spaces at the ends gone, runs of spaces made one. ValueError when it cannot be a name."""
    if not isinstance(text, str):
        raise ValueError("The name must be text.")
    text = unicodedata.normalize("NFC", " ".join(text.split()))
    if len(text) > MAX:
        raise ValueError(f"The name can have at most {MAX} characters.")
    # Cc control, Cf invisible (also the marks that turn the writing direction), Cs half a character, Co and Cn no character at all.
    # A joiner (U+200D) holds emoji and some scripts together, so it may stay.
    if any(unicodedata.category(c) in ("Cc", "Cf", "Cs", "Co", "Cn") and c != "‍" for c in text):
        raise ValueError("The name has a character that cannot be shown.")
    return "" if text.casefold() == BRAND.casefold() else text


def _read(folder=None):
    """The file as a dict, {} when it is missing. ValueError when it makes no sense or a newer core wrote it; also OSError,
    PlacesError and StoreError."""
    raw = store._read_bytes(_folder(folder) / NAME)
    if raw is None:
        return {}
    data = json.loads(raw.decode("utf-8-sig"))
    if not isinstance(data, dict) or data.get("format") != FORMAT:
        raise ValueError(f"{NAME} is not format {FORMAT}")
    return data


def name(folder=None):
    """The display name, or "" when none is set or it cannot be read."""
    try:
        return clean(_read(folder).get("name", ""))
    except Exception:
        return ""


def asked(folder=None):
    """True when nobody needs to be asked: the question was answered, or an answer could not be saved now."""
    try:
        return bool(_read(folder))
    except Exception:
        return True


def save(text, folder=None):
    """Save the name ("" keeps the brand) and return it. ValueError: not a name, or a newer core wrote the file; PlacesError or
    StoreError: it could not be saved. Unknown fields in the file are kept."""
    new = clean(text)
    folder = _folder(folder)
    with store.locked(folder / LOCK, "name settings"):
        data = store.read_strict(folder / NAME, {})
        found = data.get("format", FORMAT)
        if isinstance(found, int) and found > FORMAT:
            raise ValueError(f"{NAME} was written by a newer iSaya. Update iSaya on this computer first.")
        store.write_whole(folder / NAME, {**data, "format": FORMAT, "name": new})
    return new


def app_name(app, folder=None):
    """What an app calls itself: "Nova md", or "iSaya md" without a name. `app` is its folder name ("iSaya-md")."""
    return f"{name(folder) or BRAND} {app.split('-', 1)[1]}"


def fill(page, folder=None):
    """A served page (bytes) with every __ISAYA_NAME__ replaced by the name (or the brand), escaped for text and attributes."""
    return page.replace(SLOT, escape(name(folder) or BRAND, quote=True).encode("utf-8"))
