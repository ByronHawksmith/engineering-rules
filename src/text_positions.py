"""Shared character-offset line lookup for deterministic source scans."""

from __future__ import annotations


def line_number(source: str, offset: int) -> int:
    return source.count('\n', 0, offset) + 1
