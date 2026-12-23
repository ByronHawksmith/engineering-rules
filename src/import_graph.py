"""Extract TypeScript and Python module dependencies without third-party parsers."""

from __future__ import annotations

import ast
from pathlib import Path
import re

from code_js_lex import mask_js
from config import load_config
from text_positions import line_number

STATEMENT_START = re.compile(r'(?:^|[;\n])\s*(?P<keyword>import|export)\b')
STATEMENT_END = re.compile(r';')
FROM_TOKEN = re.compile(r'\bfrom\b')
DYNAMIC_IMPORT = re.compile(r'\bimport\s*\(')


def _statement_end(masked: str, start: int) -> int:
    match = STATEMENT_END.search(masked, start)
    return match.end() if match else len(masked)


def _static_import(source: str, masked: str, start: int) -> dict[str, object] | None:
    end = _statement_end(masked, start)
    statement = source[start:end]
    masked_statement = masked[start:end]
    if not re.match(r'\s*(?:import|export)\b', masked_statement):
        return None
    from_match = FROM_TOKEN.search(masked_statement)
    if from_match:
        tail = source[start + from_match.end():end]
        quote = re.match(r"\s*(['\"])([^'\"]+)\1", tail)
        if not quote:
            return None
        specifier = quote.group(2)
        offset = start + from_match.end() + quote.start(2)
    else:
        quote = re.match(r"\s*(?:type\s+)?(['\"])([^'\"]+)\1", source[start:end].split(';', 1)[0])
        if not quote or not re.match(r'\s*import\b', masked_statement):
            return None
        specifier = quote.group(2)
        offset = start + quote.start(2)
    type_only = bool(re.match(r'\s*(?:import|export)\s+type\b', masked_statement))
    return {'specifier': specifier, 'type_only': type_only, 'line': line_number(source, offset)}


def ts_imports(source: str) -> list[dict[str, object]]:
    masked = mask_js(source)
    records: list[dict[str, object]] = []
    for match in STATEMENT_START.finditer(masked):
        parsed = _static_import(source, masked, match.start('keyword'))
        if parsed:
            records.append(parsed)
    for match in DYNAMIC_IMPORT.finditer(masked):
        tail = source[match.end():]
        quote = re.match(r"\s*(['\"])([^'\"]+)\1", tail)
        if quote:
            offset = match.end() + quote.start(2)
            records.append({
                'specifier': quote.group(2),
                'type_only': False,
                'line': line_number(source, offset),
            })
    unique = {(item['line'], item['specifier'], item['type_only']): item for item in records}
    return [unique[key] for key in sorted(unique, key=lambda key: (key[0], key[1]))]


def python_imports(source: str) -> list[dict[str, object]]:
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return []
    records: list[dict[str, object]] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                records.append({'specifier': alias.name, 'type_only': False, 'line': node.lineno})
        elif isinstance(node, ast.ImportFrom) and node.module:
            prefix = '.' * node.level
            records.append({'specifier': prefix + node.module, 'type_only': False, 'line': node.lineno})
    records.sort(key=lambda item: (int(item['line']), str(item['specifier'])))
    return records


def _ts_relative_target(root: Path, path: Path, specifier: str) -> str | None:
    clean = specifier.split('?', 1)[0]
    target = (path.parent / clean).resolve()
    if not target.is_file():
        return None
    try:
        return target.relative_to(root.resolve()).as_posix()
    except ValueError:
        return None


def _python_relative_target(root: Path, path: Path, specifier: str) -> str | None:
    clean = specifier.split('?', 1)[0]
    if clean.startswith('.'):
        level = len(clean) - len(clean.lstrip('.'))
        module = clean[level:].replace('.', '/') if clean[level:] else ''
        base = path.parent
        for _ in range(level - 1):
            base = base.parent
        candidate = base / (module + '.py' if module else '__init__.py')
        return candidate.relative_to(root.resolve()).as_posix() if candidate.is_file() else None
    parts = clean.split('.')
    directories = [path.parent, root / 'scripts', root / 'tests', root / 'examples' / 'architecture']
    for directory in directories:
        candidate = directory.joinpath(*parts).with_suffix('.py')
        if candidate.is_file():
            return candidate.resolve().relative_to(root.resolve()).as_posix()
    return None


def module_imports(root: Path, path: Path) -> list[dict[str, object]]:
    """Return resolved repo-relative local paths plus external specifiers."""
    root = root.resolve()
    text = path.read_text(encoding='utf-8')
    relative = path.relative_to(root).as_posix()
    is_python = path.suffix == '.py'
    raw_records = python_imports(text) if is_python else ts_imports(text)
    resolved: list[dict[str, object]] = []
    for record in raw_records:
        specifier = str(record['specifier'])
        local = None
        if specifier.startswith('.') or is_python:
            local = (
                _python_relative_target(root, path, specifier)
                if is_python
                else _ts_relative_target(root, path, specifier)
            )
        resolved.append({
            'source': relative,
            'specifier': specifier,
            'type_only': bool(record['type_only']),
            'line': int(record['line']),
            'local': local,
            'relative': specifier.startswith('.'),
            'python': is_python,
        })
    return resolved


def architecture_roots(config: dict | None = None) -> list[str]:
    resolved = config or load_config()
    architecture = resolved.get('architecture', {})
    roots = architecture.get('roots') or resolved.get('scan_roots') or []
    return [str(root).strip('/') for root in roots if str(root).strip()]


def repository_modules(root: Path, config: dict | None = None) -> list[Path]:
    root = root.resolve()
    modules: list[Path] = []
    for directory in architecture_roots(config):
        base = root / directory
        if not base.is_dir():
            continue
        modules.extend(sorted(path for path in base.rglob('*') if path.suffix in ('.ts', '.py')))
    return modules
