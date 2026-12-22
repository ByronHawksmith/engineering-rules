"""Aggregate deterministic architecture, naming, language, and reuse rules."""

from __future__ import annotations

from pathlib import Path

from architecture_policy import check_architecture
from config import load_config
from duplication_policy import check_duplication
from language_policy import check_language
from naming_policy import check_naming

CHECKERS = (check_architecture, check_naming, check_language, check_duplication)


def check_engineering_rules(root: Path, config: dict | None = None) -> list[str]:
    resolved = config or load_config()
    findings: list[str] = []
    for checker in CHECKERS:
        findings.extend(checker(root, resolved))
    return sorted(set(findings))
