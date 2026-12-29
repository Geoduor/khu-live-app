"""
pictures.py: pictures that live in the database (players' photos, shop pictures, logos), kept in memory once asked for.

The database is paid by what it sends, and a photo is a few hundred kilobytes. Without this, anybody who asks for the same
picture over and over ("?x=1", "?x=2") makes the database send it every time. A change on the admin page empties it (main.py).
"""
import threading
import time
from collections import OrderedDict

MOST_BYTES = 24 * 1024 * 1024
SECONDS = 300  # a photo that the import from KHU's website replaces shows after this at the latest

_kept: OrderedDict = OrderedDict()  # {(kind, id): (when it was read, (mime, bytes))}, the one asked for longest ago first
_lock = threading.Lock()
_state = {"bytes": 0, "round": 0}


def round_() -> int:
    """Goes up with every change: a picture read before one must not be kept after it."""
    return _state["round"]


def get(key):
    with _lock:
        at, found = _kept.get(key, (0, None))
        if not found:
            return None
        if time.time() - at > SECONDS:
            _drop(key)
            return None
        _kept.move_to_end(key)
        return found


def keep(key, found, asked: int):
    """asked: round_() from before the picture was read."""
    with _lock:
        if asked != _state["round"] or len(found[1]) > MOST_BYTES:
            return
        if key in _kept:
            _drop(key)
        _kept[key] = (time.time(), found)
        _state["bytes"] += len(found[1])
        while _state["bytes"] > MOST_BYTES:
            _drop(next(iter(_kept)))


def _drop(key):
    _state["bytes"] -= len(_kept.pop(key)[1][1])


def clear():
    with _lock:
        _kept.clear()
        _state.update(bytes=0, round=_state["round"] + 1)
