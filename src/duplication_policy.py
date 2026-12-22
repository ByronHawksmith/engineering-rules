"""Detect duplicated function bodies across tracked TypeScript and Python code."""

from __future__ import annotations

import ast
from collections import defaultdict
from pathlib import Path
import re

from code_metrics_js import js_metrics
from config import load_config

MIN_NORMALIZED_CHARS = 80
SCAN_ROOTS = ('apps', 'packages', 'scripts', 'tests', 'experiments', 'examples')
WHITESPACE = re.compile(r'\s+')


def _normalize(source: str) -> str:
    return WHITESPACE.sub(' ', source).strip()


def _ts_records(root: Path, config: dict) -> list[dict[str, object]]:
    minimum = int(config['duplication']['min_normalized_chars'])
    records: list[dict[str, object]] = []
    for directory in config['scan_roots']:
        base = root / directory
        if not base.is_dir():
            continue
        for path in sorted(base.rglob('*.ts')):
            source = path.read_text(encoding='utf-8')
            relative = path.relative_to(root).as_posix()
            for function in js_metrics(source)['functions']:
                body = source[int(function['body_start']):int(function['body_end']) + 1]
                normalized = _normalize(body)
                if len(normalized) < minimum:
                    continue
                records.append({
                    'path': relative,
                    'line': int(function['start_line']),
                    'name': str(function['name']),
                    'normalized': normalized,
                })
    return records


def _python_body(node: ast.FunctionDef | ast.AsyncFunctionDef) -> list[ast.stmt]:
    body = node.body
    first = body[0] if body else None
    if (
        isinstance(first, ast.Expr)
        and isinstance(first.value, ast.Constant)
        and isinstance(first.value.value, str)
    ):
        return body[1:]
    return body


def _is_stub(body: list[ast.stmt]) -> bool:
    if len(body) != 1:
        return False
    statement = body[0]
    if isinstance(statement, ast.Pass):
        return True
    return (
        isinstance(statement, ast.Expr)
        and isinstance(statement.value, ast.Constant)
        and statement.value.value is Ellipsis
    )


def _python_records(root: Path, config: dict) -> list[dict[str, object]]:
    minimum = int(config['duplication']['min_normalized_chars'])
    records: list[dict[str, object]] = []
    for directory in config['scan_roots']:
        base = root / directory
        if not base.is_dir():
            continue
        for path in sorted(base.rglob('*.py')):
            source = path.read_text(encoding='utf-8')
            relative = path.relative_to(root).as_posix()
            try:
                tree = ast.parse(source)
            except SyntaxError:
                continue
            for node in ast.walk(tree):
                if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    continue
                body = _python_body(node)
                if _is_stub(body):
                    continue
                module = ast.Module(body=body, type_ignores=[])
                normalized = _normalize(ast.dump(module, include_attributes=False))
                if len(normalized) < minimum:
                    continue
                records.append({
                    'path': relative,
                    'line': int(node.lineno),
                    'name': node.name,
                    'normalized': normalized,
                })
    return records


def _duplicate_groups(records: list[dict[str, object]]) -> list[list[dict[str, object]]]:
    groups: dict[str, list[dict[str, object]]] = defaultdict(list)
    for record in records:
        groups[str(record['normalized'])].append(record)
    duplicates = [group for group in groups.values() if len(group) > 1]
    duplicates.sort(key=lambda group: (str(group[0]['path']), int(group[0]['line'])))
    return duplicates


def check_duplication(root: Path, config: dict | None = None) -> list[str]:
    resolved = config or load_config()
    root = root.resolve()
    records = _ts_records(root, resolved) + _python_records(root, resolved)
    findings: list[str] = []
    for group in _duplicate_groups(records):
        ordered = sorted(group, key=lambda item: (str(item['path']), int(item['line'])))
        first = ordered[0]
        for duplicate in ordered[1:]:
            label = f"{duplicate['path']}:{duplicate['line']}:{duplicate['name']}"
            original = f"{first['path']}:{first['line']}:{first['name']}"
            findings.append(f'RULE-DUPLICATION {label} duplicates {original}')
    return sorted(set(findings))
