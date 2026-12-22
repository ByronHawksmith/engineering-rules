"""Read, apply, and render the shrinking legacy code-quality baseline."""

from __future__ import annotations

from collections import defaultdict
from pathlib import Path

from code_limits import MAX_LINE_LENGTH

KINDS = frozenset(('file', 'function', 'lines', 'nesting'))


def empty_baseline() -> dict[str, object]:
    return {'file': {}, 'function': {}, 'lines': {}, 'nesting': {}}


def load_baseline(path: Path) -> dict[str, object]:
    baseline = empty_baseline()
    if not path.exists():
        return baseline
    for number, line in enumerate(path.read_text(encoding='utf-8').splitlines(), start=1):
        if not line.strip() or line.startswith('#'):
            continue
        parts = line.split('\t')
        if len(parts) != 5 or parts[0] not in KINDS:
            raise ValueError(f'{path}:{number}: invalid baseline row')
        kind, target, key, maximum, count = parts
        try:
            max_value, count_value = int(maximum), int(count)
        except ValueError as error:
            raise ValueError(f'{path}:{number}: non-integer baseline limit') from error
        if kind in ('file', 'nesting'):
            baseline[kind][target] = max_value
        elif kind == 'function':
            baseline[kind][(target, key)] = (max_value, count_value)
        else:
            baseline[kind][target] = count_value
    return baseline


def _function_rows(findings: list[dict[str, object]]) -> list[str]:
    grouped: dict[tuple[str, str], list[int]] = defaultdict(list)
    for finding in findings:
        if finding['kind'] == 'function':
            key = (str(finding['path']), str(finding['key']))
            grouped[key].append(int(finding['length']))
    return [
        f'function\t{path}\t{key}\t{max(values)}\t{len(values)}'
        for (path, key), values in sorted(grouped.items())
    ]


def collect_baseline(findings: list[dict[str, object]], max_line_length: int = MAX_LINE_LENGTH) -> list[str]:
    files: dict[str, int] = {}
    nesting: dict[str, int] = {}
    lines: dict[str, list[int]] = defaultdict(list)
    for finding in findings:
        kind = finding['kind']
        path = str(finding['path'])
        if kind == 'file':
            files[path] = max(files.get(path, 0), int(finding['length']))
        elif kind == 'nesting':
            nesting[path] = max(nesting.get(path, 0), int(finding['length']))
        elif kind == 'line':
            lines[path].append(int(finding['length']))
    rows = [f'file\t{path}\t-\t{value}\t1' for path, value in sorted(files.items())]
    rows += _function_rows(findings)
    rows += [
        f'lines\t{path}\t-\t{max_line_length}\t{len(values)}'
        for path, values in sorted(lines.items())
    ]
    rows += [f'nesting\t{path}\t-\t{value}\t1' for path, value in sorted(nesting.items())]
    return rows


def group_findings(findings: list[dict[str, object]]) -> dict[str, object]:
    groups: dict[str, dict[object, list[dict[str, object]]]] = {
        'file': defaultdict(list),
        'function': defaultdict(list),
        'line': defaultdict(list),
        'nesting': defaultdict(list),
        'name': defaultdict(list),
        'syntax': defaultdict(list),
    }
    for finding in findings:
        kind = str(finding['kind'])
        path = str(finding['path'])
        key = (path, str(finding['key'])) if kind == 'function' else path
        groups[kind][key].append(finding)
    return groups


def _messages(values: list[dict[str, object]]) -> list[str]:
    return [str(item['message']) for item in values]


def _apply_max(groups: dict[str, object], allowed: dict[str, int]) -> list[str]:
    messages = []
    for path, values in groups.items():
        maximum = max(int(item['length']) for item in values)
        if allowed.get(path) is None or maximum > allowed[path]:
            messages.extend(_messages(values))
    return messages


def _apply_functions(groups: dict[str, object], baseline: dict[str, object]) -> list[str]:
    messages = []
    for key, values in groups.items():
        path, name = key
        lengths = [int(item['length']) for item in values]
        allowed = baseline['function'].get((path, name))
        if allowed and len(values) <= allowed[1] and max(lengths) <= allowed[0]:
            continue
        messages.extend(_messages(values))
    return messages


def _apply_lines(groups: dict[str, object], baseline: dict[str, object]) -> list[str]:
    messages = []
    for path, values in groups.items():
        if len(values) > baseline['lines'].get(path, 0):
            messages.extend(_messages(values))
    return messages


def apply_baseline(findings: list[dict[str, object]],
                   baseline: dict[str, object]) -> list[str]:
    groups = group_findings(findings)
    messages = _apply_max(groups['file'], baseline['file'])
    messages += _apply_max(groups['nesting'], baseline['nesting'])
    messages += _apply_functions(groups['function'], baseline)
    messages += _apply_lines(groups['line'], baseline)
    messages += _messages([item for values in groups['name'].values() for item in values])
    messages += _messages([item for values in groups['syntax'].values() for item in values])
    return sorted(set(messages))
