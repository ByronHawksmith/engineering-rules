"""Deterministic restrictions on language features, unsafe types, and suppressions."""

from __future__ import annotations

import ast
from pathlib import Path
import re

from code_js_lex import mask_js
from config import load_config
from text_positions import line_number

SCAN_ROOTS = ('apps', 'packages', 'scripts', 'tests', 'experiments', 'examples')
FORBIDDEN_IDENTIFIERS = ('any', 'arguments', 'debugger', 'var')
SUPPRESSION = re.compile(r'@ts-(?:ignore|expect-error|nocheck|check)|biome-ignore|eslint-disable')
NON_ERASABLE = re.compile(r'\b(?:enum|namespace)\b')
INLINE_TYPE = re.compile(r'\b(?:import|export)\s+(?:type\s+)?\{[^}]*\btype\s+[A-Za-z_$][\w$]*')
PARAMETER_PROPERTY = re.compile(r'\bconstructor\s*\([^)]*\b(?:public|private|protected|readonly)\s+[A-Za-z_$]')
IMPORT_EQUALS = re.compile(r'\b(?:import|export)\s+[A-Za-z_$][\w$]*\s*=')
PYTHON_BANNED = frozenset({'__import__', 'eval', 'exec'})


def _identifier_findings(source: str, masked: str, relative: str) -> list[str]:
    findings: list[str] = []
    for identifier in FORBIDDEN_IDENTIFIERS:
        for match in re.finditer(rf'\b{identifier}\b', masked):
            line = line_number(source, match.start())
            findings.append(f'RULE-LANGUAGE-IDENTIFIER {relative}:{line}: {identifier}')
    return findings


def _pattern_findings(source: str, masked: str, relative: str) -> list[str]:
    findings: list[str] = []
    patterns = (
        (SUPPRESSION, source, 'SUPPRESSION'),
        (NON_ERASABLE, masked, 'NON_ERASABLE'),
        (INLINE_TYPE, masked, 'INLINE_TYPE'),
        (PARAMETER_PROPERTY, masked, 'PARAMETER_PROPERTY'),
        (IMPORT_EQUALS, masked, 'IMPORT_EQUALS'),
    )
    for pattern, text, label in patterns:
        for match in pattern.finditer(text):
            line = line_number(text, match.start())
            findings.append(f'RULE-LANGUAGE-{label} {relative}:{line}: {match.group(0).split()[0]}')
    return findings


def _typescript_findings(path: Path, relative: str) -> list[str]:
    source = path.read_text(encoding='utf-8')
    masked = mask_js(source)
    findings = _identifier_findings(source, masked, relative)
    findings.extend(_pattern_findings(source, masked, relative))
    return findings


def _python_findings(path: Path, relative: str) -> list[str]:
    try:
        tree = ast.parse(path.read_text(encoding='utf-8'))
    except SyntaxError:
        return []
    findings: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in PYTHON_BANNED:
            findings.append(f'RULE-LANGUAGE-PYTHON-CALL {relative}:{node.lineno}: {node.func.id}')
        if isinstance(node, ast.ImportFrom) and node.module == '__future__':
            continue
    return findings


def check_language(root: Path, config: dict | None = None) -> list[str]:
    resolved = config or load_config()
    root = root.resolve()
    findings: list[str] = []
    for directory in resolved['scan_roots']:
        base = root / directory
        if not base.is_dir():
            continue
        for path in sorted(base.rglob('*')):
            if path.suffix not in ('.ts', '.py'):
                continue
            relative = path.relative_to(root).as_posix()
            findings.extend(
                _python_findings(path, relative)
                if path.suffix == '.py'
                else _typescript_findings(path, relative)
            )
    return sorted(set(findings))
