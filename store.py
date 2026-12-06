"""Bounded in-memory upload store shared by the route and node."""

from collections import OrderedDict
from threading import RLock
from uuid import uuid4

MAX_UPLOAD = 50 * 1024 * 1024
MAX_CACHE = 512 * 1024 * 1024
_items: OrderedDict[str, bytes] = OrderedDict()
_size = 0
_lock = RLock()


def put(data: bytes) -> str:
    global _size
    key = uuid4().hex
    with _lock:
        while _items and _size + len(data) > MAX_CACHE:
            _, old = _items.popitem(last=False)
            _size -= len(old)
        _items[key] = data
        _size += len(data)
    return key


def get(key: str) -> bytes | None:
    with _lock:
        data = _items.get(key)
        if data is not None:
            _items.move_to_end(key)
        return data
