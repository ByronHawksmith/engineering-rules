"""In-process adapter for the reservation contract fixture."""

from threading import Lock


class Stock:
    def __init__(self, units: int):
        self._lock = Lock()
        self._units = units

    def available(self) -> int:
        with self._lock:
            return self._units

    def compare_and_set(self, expected: int, remaining: int) -> bool:
        with self._lock:
            if self._units != expected:
                return False
            self._units = remaining
            return True
