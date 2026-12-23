"""Syntax-aware enforcement of type-only and implementation module roles."""

from __future__ import annotations

import json
from pathlib import Path
import re
import subprocess
from typing import Any

HELPER = Path(__file__).with_name('module_kinds.ts')


def _glob_regex(pattern: str) -> re.Pattern[str]:
    parts: list[str] = ['^']
    index = 0
    while index < len(pattern):
        if pattern.startswith('**/', index):
            parts.append('(?:.*/)?')
            index += 3
        elif pattern.startswith('**', index):
            parts.append('.*')
            index += 2
        elif pattern[index] == '*':
            parts.append('[^/]*')
            index += 1
        elif pattern[index] == '?':
            parts.append('[^/]')
            index += 1
        else:
            parts.append(re.escape(pattern[index]))
            index += 1
    parts.append('$')
    return re.compile(''.join(parts))


def _discover(root: Path, roots: list[str], patterns: list[str]) -> list[dict[str, str]]:
    matchers = [_glob_regex(pattern) for pattern in patterns]
    entries: list[dict[str, str]] = []
    for configured in roots:
        directory = root / configured
        if not directory.is_dir():
            continue
        for path in sorted(directory.rglob('*.ts')):
            if not path.is_file():
                continue
            relative = path.relative_to(root).as_posix()
            role = 'type_only' if any(matcher.match(relative) for matcher in matchers) else 'implementation'
            entries.append({'path': relative, 'role': role})
    return entries


def _tooling_root(root: Path, value: object) -> Path:
    configured = Path(str(value or 'tooling'))
    return configured if configured.is_absolute() else root / configured


def _run_helper(root: Path, tooling: Path, entries: list[dict[str, str]]) -> list[str]:
    if not (tooling / 'package.json').is_file():
        return [f'RULE-MODULE-KINDS-TOOLCHAIN missing tooling package: {tooling}']
    command = ['node', str(HELPER), str(root), str(tooling)]
    try:
        result = subprocess.run(
            command,
            input=json.dumps(entries),
            text=True,
            capture_output=True,
            check=False,
        )
    except OSError as error:
        return [f'RULE-MODULE-KINDS-TOOLCHAIN node unavailable: {error}']
    if result.returncode != 0:
        detail = result.stderr.strip() or f'exit {result.returncode}'
        return [f'RULE-MODULE-KINDS-TOOLCHAIN {detail}']
    return sorted(line for line in result.stdout.splitlines() if line.strip())


def check_module_kinds(root: Path, config: dict[str, Any]) -> list[str]:
    settings = config.get('module_kinds', {})
    roots = [str(item) for item in settings.get('roots', [])]
    patterns = [str(item) for item in settings.get('type_only', [])]
    if not roots:
        return []
    entries = _discover(root, roots, patterns)
    tooling = _tooling_root(root, settings.get('tooling', 'tooling'))
    return _run_helper(root, tooling, entries)
