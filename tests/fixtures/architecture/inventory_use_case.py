"""Reservation use case and the storage guarantee it consumes."""

from typing import Protocol

from inventory_core import remaining_after


class ReservationStock(Protocol):
    def available(self) -> int: ...

    def compare_and_set(self, expected: int, remaining: int) -> bool: ...


def reserve_last_unit(stock: ReservationStock) -> bool:
    before = stock.available()
    after = remaining_after(before, 1)
    return after is not None and stock.compare_and_set(before, after)
