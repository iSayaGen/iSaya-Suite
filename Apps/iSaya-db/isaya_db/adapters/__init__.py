"""Adapter registry: maps a `SourceRef.kind` to a factory that opens a `Source`."""
from __future__ import annotations

from typing import Callable

from isaya_db.source import Source, SourceError, SourceRef

_FACTORIES: dict[str, Callable[[SourceRef], Source]] = {}


def register(kind: str, factory: Callable[[SourceRef], Source]) -> None:
    _FACTORIES[kind] = factory


def open_source(ref: SourceRef) -> Source:
    try:
        factory = _FACTORIES[ref.kind]
    except KeyError:
        raise SourceError("bad_request", f"unknown source kind: {ref.kind!r}") from None
    return factory(ref)


from isaya_db.adapters import fake as _fake  # noqa: E402,F401  (registers "fake")
from isaya_db.adapters import sqlite as _sqlite  # noqa: E402,F401  (registers "sqlite")
