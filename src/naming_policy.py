"""Deterministic readability rules for declared names and module filenames."""

from __future__ import annotations

import ast
from pathlib import Path
import re

from code_js_lex import mask_js
from code_metrics_js import js_metrics
from config import load_config
from text_positions import line_number

PLACEHOLDER_NAMES = frozenset({
    'data', 'foo', 'bar', 'baz', 'thing', 'stuff', 'temp', 'tmp', 'val', 'obj',
    'helper', 'helpers', 'util', 'utils', 'common', 'misc', 'service', 'manager',
})
BANNED_FILE_STEMS = frozenset({'helper', 'helpers', 'util', 'utils', 'common', 'misc', 'temp', 'tmp', 'data'})
DECLARATION = re.compile(r'\b(?:const|let|var)\s+(?P<name>[A-Za-z_$][\w$]*)\b')
TYPE_DECLARATION = re.compile(r'\b(?:class|interface|type)\s+(?P<name>[A-Za-z_$][\w$]*)\b')
PASCAL_CASE = re.compile(r'^[A-Z][A-Za-z0-9]*$')


def _name_issue(name: str, label: str, line: int, kind: str, placeholder_names: set[str]) -> list[str]:
    if name == '_':
        return []
    if len(name) == 1:
        return [f'RULE-NAME-SHORT {label}:{line}: {kind} {name}']
    if name.lower() in placeholder_names:
        return [f'RULE-NAME-PLACEHOLDER {label}:{line}: {kind} {name}']
    return []


def _type_name_findings(source: str, masked: str, label: str, placeholder_names: set[str]) -> list[str]:
    findings: list[str] = []
    for match in TYPE_DECLARATION.finditer(masked):
        name = match.group('name')
        line = line_number(source, match.start('name'))
        if not PASCAL_CASE.fullmatch(name):
            findings.append(f'RULE-NAME-TYPE {label}:{line}: type {name}')
        findings.extend(_name_issue(name, label, line, 'type', placeholder_names))
    return findings


def _ts_declaration_findings(source: str, masked: str, label: str, placeholder_names: set[str]) -> list[str]:
    findings: list[str] = []
    for match in DECLARATION.finditer(masked):
        name = match.group('name')
        line = line_number(source, match.start('name'))
        findings.extend(_name_issue(name, label, line, 'binding', placeholder_names))
    return findings


def _ts_function_findings(source: str, label: str, placeholder_names: set[str]) -> list[str]:
    findings: list[str] = []
    for function in js_metrics(source)['functions']:
        name = str(function['name'])
        if name in ('(arrow)', '(anonymous)', 'constructor'):
            continue
        line = int(function['start_line'])
        findings.extend(_name_issue(name, label, line, 'function', placeholder_names))
    return findings


def _ts_findings(path: Path, relative: str, placeholder_names: set[str]) -> list[str]:
    source = path.read_text(encoding='utf-8')
    masked = mask_js(source)
    findings = _ts_declaration_findings(source, masked, relative, placeholder_names)
    findings.extend(_type_name_findings(source, masked, relative, placeholder_names))
    findings.extend(_ts_function_findings(source, relative, placeholder_names))
    return findings


def _python_name_findings(path: Path, relative: str, placeholder_names: set[str]) -> list[str]:
    tree = ast.parse(path.read_text(encoding='utf-8'))
    findings: list[str] = []
    for node in ast.walk(tree):
        names: list[tuple[str, str]] = []
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            names.append((node.name, 'function'))
        elif isinstance(node, ast.ClassDef):
            names.append((node.name, 'class'))
        elif isinstance(node, ast.Name) and isinstance(node.ctx, ast.Store):
            names.append((node.id, 'binding'))
        for name, kind in names:
            line = int(getattr(node, 'lineno', 1))
            findings.extend(_name_issue(name, relative, line, kind, placeholder_names))
            if kind == 'class' and not PASCAL_CASE.fullmatch(name):
                findings.append(f'RULE-NAME-TYPE {relative}:{line}: type {name}')
    return findings


def _file_findings(path: Path, relative: str, banned_stems: set[str]) -> list[str]:
    if path.stem.lower() in banned_stems:
        return [f'RULE-FILE-NAME {relative}: generic filename {path.name}']
    return []


def check_naming(root: Path, config: dict | None = None) -> list[str]:
    resolved = config or load_config()
    root = root.resolve()
    placeholder_names = set(resolved['naming']['placeholder_names'])
    banned_stems = set(resolved['naming']['banned_file_stems'])
    findings: list[str] = []
    for directory in resolved['scan_roots']:
        base = root / directory
        if not base.is_dir():
            continue
        for path in sorted(base.rglob('*')):
            if path.suffix not in ('.ts', '.py'):
                continue
            relative = path.relative_to(root).as_posix()
            findings.extend(_file_findings(path, relative, banned_stems))
            findings.extend(
                _python_name_findings(path, relative, placeholder_names)
                if path.suffix == '.py'
                else _ts_findings(path, relative, placeholder_names)
            )
    return sorted(set(findings))
