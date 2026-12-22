"""Shared temporary-repository fixture writer for Python unit tests."""

from __future__ import annotations

from pathlib import Path


def write_fixture(root: Path, relative: str, text: str) -> Path:
    path = root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding='utf-8')
    return path
