"""Deterministic repository layout, required paths, and source-root checks."""

from __future__ import annotations

import os
from pathlib import Path

from config import load_config

CODE_SUFFIXES = frozenset({'.ts', '.tsx', '.js', '.mjs', '.cjs', '.py'})
DEFAULT_IGNORED = frozenset({'.git', 'node_modules', 'tooling'})


def _settings(config: dict | None) -> dict:
    return (config or load_config()).get('layout') or {}


def _required_findings(root: Path, settings: dict) -> list[str]:
    findings = []
    for relative in settings.get('required', ()):
        if not (root / str(relative)).exists():
            findings.append(f'LAYOUT-MISSING {relative}')
    return findings


def _forbidden_findings(root: Path, settings: dict) -> list[str]:
    findings = []
    for relative in settings.get('forbidden', ()):
        if (root / str(relative)).exists():
            findings.append(f'LAYOUT-FORBIDDEN {relative}')
    return findings


def _code_paths(root: Path, ignored: set[str]):
    for current, directories, files in os.walk(root):
        directories[:] = sorted(name for name in directories if name not in ignored)
        base = Path(current)
        for name in sorted(files):
            path = base / name
            if path.suffix in CODE_SUFFIXES:
                yield path


def _source_root_findings(root: Path, settings: dict) -> list[str]:
    roots = [str(value).strip('/') for value in settings.get('source_roots', ())]
    if not roots:
        return []
    ignored = set(DEFAULT_IGNORED) | {str(value) for value in settings.get('ignored', ())}
    findings = []
    for path in _code_paths(root, ignored):
        relative = path.relative_to(root).as_posix()
        if any(relative == prefix or relative.startswith(f'{prefix}/') for prefix in roots):
            continue
        findings.append(f'LAYOUT-SOURCE-OUTSIDE-ROOT {relative}')
    return findings


def _top_level_findings(root: Path, settings: dict) -> list[str]:
    permitted = settings.get('permitted_top_level')
    if permitted is None:
        return []
    allowed = {str(value) for value in permitted}
    findings = []
    for child in sorted(root.iterdir()):
        if child.name.startswith('.') or child.name in allowed:
            continue
        findings.append(f'LAYOUT-UNKNOWN-ROOT {child.name}')
    return findings


def check_layout(root: Path, config: dict | None = None) -> list[str]:
    root = Path(root).resolve()
    settings = _settings(config)
    if not settings:
        return []
    findings = _required_findings(root, settings)
    findings.extend(_forbidden_findings(root, settings))
    findings.extend(_source_root_findings(root, settings))
    findings.extend(_top_level_findings(root, settings))
    return sorted(set(findings))
