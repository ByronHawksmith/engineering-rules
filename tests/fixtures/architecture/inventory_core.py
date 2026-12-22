"""Domain decision for the inventory architecture fixture."""

from __future__ import annotations


def remaining_after(available: int, quantity: int) -> int | None:
    if not 0 < quantity <= available:
        return None
    return available - quantity
