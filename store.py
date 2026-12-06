"""Bounded in-memory upload store shared by the route and node."""

from collections import OrderedDict
from threading import RLock
from uuid import uuid4

MAX_UPLOAD = 50 * 1024 * 1024
MAX_CACHE = 512 * 1024 * 1024
_items: OrderedDict[str, bytes] = OrderedDict()
_sources: dict[str, str] = {}
_size = 0
_lock = RLock()


def put(data: bytes, source: str = "") -> str:
    global _size
    key = uuid4().hex
    with _lock:
        while _items and _size + len(data) > MAX_CACHE:
            old_key, old = _items.popitem(last=False)
            _sources.pop(old_key, None)
            _size -= len(old)
        _items[key] = data
        if source:
            _sources[key] = source
        _size += len(data)
    return key


def get(key: str) -> bytes | None:
    with _lock:
        data = _items.get(key)
        if data is not None:
            _items.move_to_end(key)
        return data


def source_of(key: str) -> str | None:
    with _lock:
        return _sources.get(key) if key in _items else None
