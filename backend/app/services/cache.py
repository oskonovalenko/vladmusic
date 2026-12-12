import time
from typing import Any


class TTLCache:
    def __init__(self, maxsize: int = 512) -> None:
        self.maxsize = maxsize
        self._d: dict[Any, tuple[float, Any]] = {}

    def get(self, key):
        item = self._d.get(key)
        if not item:
            return None
        if item[0] < time.time():
            self._d.pop(key, None)
            return None
        return item[1]

    def set(self, key, value, ttl: float) -> None:
        if len(self._d) >= self.maxsize:
            now = time.time()
            for k in [k for k, (e, _) in self._d.items() if e < now] or [next(iter(self._d))]:
                self._d.pop(k, None)
        self._d[key] = (time.time() + ttl, value)

    def pop(self, key) -> None:
        self._d.pop(key, None)
