"""Zero-dependency code-quality checks for repository source files.

Limits cover file size, function body size, line width, control nesting, and
basic declaration naming. Purity, dependency direction, and slice boundaries
remain enforced by js_core_boundary, dependency_policy, and architecture tests.
"""

from __future__ import annotations

from pathlib import Path
import re
import sys

from code_js_lex import line_index, line_number
from code_limits import CODE_SUFFIXES
from config import load_config
from code_metrics_js import js_metrics
from code_metrics_py import py_metrics
from code_quality_baseline import (
    apply_baseline,
    collect_baseline,
    empty_baseline,
    load_baseline,
)
from security_scan import repository_files

BASELINE = 'scripts/code-quality-baseline.tsv'
JS_SUFFIXES = frozenset(('.js', '.mjs', '.cjs', '.ts', '.tsx', '.jsx'))
JS_FUNCTION_NAME = re.compile(r'^(?:[a-z][A-Za-z0-9]*|constructor)$')


def _finding(kind: str, path: str, key: str, length: int, message: str) -> dict[str, object]:
    return {'kind': kind, 'path': path, 'key': key, 'length': length, 'message': message}


def _limits(config: dict) -> dict[str, int]:
    return (config or load_config())['code_quality']


def _file_and_line_findings(label: str, lines: list[str], limits: dict[str, int]) -> list[dict[str, object]]:
    findings = []
    max_file = int(limits['max_file_lines'])
    max_line = int(limits['max_line_length'])
    if len(lines) > max_file:
        message = f'CODE-FILE-LINES {label}: {len(lines)} > {max_file}'
        findings.append(_finding('file', label, '-', len(lines), message))
    for number, line in enumerate(lines, start=1):
        if len(line) > max_line:
            message = f'CODE-LINE-LENGTH {label}:{number}: {len(line)} > {max_line}'
            findings.append(_finding('line', label, '-', len(line), message))
    return findings


def _function_findings(label: str, functions: list[dict[str, object]], limits: dict[str, int]) -> list[dict[str, object]]:
    findings = []
    max_function = int(limits['max_function_lines'])
    for function in functions:
        length = int(function['lines'])
        if length <= max_function:
            continue
        name = str(function['name'])
        message = (
            f'CODE-FUNCTION-LINES {label}:{function["start_line"]}-{function["end_line"]} '
            f'{name}: {length} > {max_function}'
        )
        findings.append(_finding('function', label, name, length, message))
    return findings


def _helper_findings(label: str, naming: list[str], nesting: int, limits: dict[str, int]) -> list[dict[str, object]]:
    findings = []
    max_nesting = int(limits['max_nesting'])
    if nesting > max_nesting:
        message = f'CODE-NESTING {label}: {nesting} > {max_nesting}'
        findings.append(_finding('nesting', label, '-', nesting, message))
    for item in naming:
        findings.append(_finding('name', label, '-', 0, str(item)))
    return findings


def _js_name_findings(label: str, functions: list[dict[str, object]]) -> list[str]:
    messages = []
    for function in functions:
        name = str(function['name'])
        if name in ('(arrow)', '(anonymous)') or JS_FUNCTION_NAME.match(name):
            continue
        messages.append(f'CODE-NAME {label}:{function["start_line"]}: function {name} must be camelCase')
    return messages


def _javascript_findings(label: str, text: str, limits: dict[str, int]) -> list[dict[str, object]]:
    metrics = js_metrics(text)
    findings = _function_findings(label, metrics['functions'], limits)
    starts = line_index(str(metrics['clean']))
    for offset in metrics['syntax_errors']:
        line = line_number(starts, int(offset))
        message = f'CODE-SYNTAX {label}:{line}: unmatched bracket'
        findings.append(_finding('syntax', label, '-', 0, message))
    naming = _js_name_findings(label, metrics['functions'])
    return findings + _helper_findings(label, naming, int(metrics['nesting']), limits)


def _python_findings(label: str, text: str, limits: dict[str, int]) -> list[dict[str, object]]:
    metrics = py_metrics(text, label)
    findings = _function_findings(label, metrics['functions'], limits)
    for message in metrics['syntax']:
        findings.append(_finding('syntax', label, '-', 0, str(message)))
    return findings + _helper_findings(label, metrics['naming'], int(metrics['nesting']), limits)


def _read_findings(label: str) -> list[dict[str, object]]:
    message = f'CODE-READ {label}: unreadable source file'
    return [_finding('syntax', label, '-', 0, message)]


def source_files(root: Path, config: dict | None = None) -> list[Path]:
    return [path for path in repository_files(root, config) if path.suffix in CODE_SUFFIXES]


def scan_file(root: Path, path: Path, config: dict | None = None) -> list[dict[str, object]]:
    limits = _limits(config or load_config())
    label = path.relative_to(root).as_posix()
    try:
        text = path.read_text(encoding='utf-8')
    except (OSError, UnicodeError):
        return _read_findings(label)
    findings = _file_and_line_findings(label, text.splitlines(), limits)
    if path.suffix == '.py':
        return findings + _python_findings(label, text, limits)
    if path.suffix in JS_SUFFIXES:
        return findings + _javascript_findings(label, text, limits)
    return findings


def repository_findings(root: Path, config: dict | None = None) -> list[dict[str, object]]:
    root = Path(root).resolve()
    resolved = config or load_config()
    findings: list[dict[str, object]] = []
    for path in source_files(root, resolved):
        findings.extend(scan_file(root, path, resolved))
    return findings


def check_code_quality(root: Path, use_baseline: bool = True, config: dict | None = None) -> list[str]:
    resolved = config or load_config()
    findings = repository_findings(root, resolved)
    baseline_path = resolved['code_quality'].get('baseline', BASELINE)
    baseline = load_baseline(Path(root).resolve() / baseline_path) if use_baseline else empty_baseline()
    return apply_baseline(findings, baseline)


def write_baseline(root: Path, config: dict | None = None) -> Path:
    resolved = config or load_config()
    root = Path(root).resolve()
    path = root / resolved['code_quality'].get('baseline', BASELINE)
    rows = collect_baseline(repository_findings(root, resolved), int(resolved['code_quality']['max_line_length']))
    path.write_text('\n'.join(rows) + '\n', encoding='utf-8')
    return path


def main(argv: list[str]) -> int:
    root = Path(__file__).resolve().parents[1]
    if argv == ['--write-baseline']:
        print(write_baseline(root))
        return 0
    if argv not in ([], ['--strict']):
        print('usage: code_quality.py [--strict|--write-baseline]', file=sys.stderr)
        return 2
    errors = check_code_quality(root, use_baseline=not argv)
    if errors:
        print('\n'.join(errors), file=sys.stderr)
        return 1
    print('PASS: code quality limits', flush=True)
    return 0


if __name__ == '__main__':
    raise SystemExit(main(sys.argv[1:]))
