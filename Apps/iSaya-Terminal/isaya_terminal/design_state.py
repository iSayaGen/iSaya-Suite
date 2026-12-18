"""The live design state, publishing side: where iSaya Terminal saves what its page published (POST /design).

The contract is docs/design-state.md. The page publishes a schedule only when something changes ("morph from A to B,
starts then, lasts this long"); server.py checks it with isaya_core.design.validate and writes it here.
Reading, checking and mixing the state (validate, current, load, read) live in isaya_core.design, shared with the
other iSaya apps; they read this file through isaya_core.design.read(path=...). Nothing is read or written at import.
"""
from . import paths


def path():
    """The Terminal's design.json, in its data folder."""
    return paths.DATA / "design.json"
