r"""The person's projects, read half: which folders belong to which project. One file in the shared data folder, `projects.json`
(format: formats/projects.md), so every app sees the same projects, with or without the Terminal's vault.

  path(folder=None)   <data folder>\projects.json. Raises places.PlacesError when there is no data folder
  read(folder=None)   (the parsed file, "") or (None, why it is unreadable). A missing file is an empty list. Never writes;
                      PlacesError only when `folder` is not given and there is no data folder

Writing stays in iSaya Terminal. `check` (isaya_core.vault) is the one shape rule for reader and writer.
"""
import json
from pathlib import Path

from . import places
from .vault import EMPTY, check, read_json_strict

NAME = "projects.json"


def path(folder=None):
    return (places.data_folder() if folder is None else Path(folder)) / NAME


def read(folder=None):
    file = path(folder)
    try:
        return check(read_json_strict(file, json.loads(json.dumps(EMPTY)))), ""
    except Exception as e:
        return None, f"projects.json unreadable ({e.__class__.__name__}: {e})"[:300]
