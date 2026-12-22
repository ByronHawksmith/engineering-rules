"""Function boundaries for the repository's bounded JavaScript structural check."""

from __future__ import annotations

import re

from code_js_lex import (
    _next_nonspace,
    bracket_pairs,
    line_index,
    line_number,
    mask_js,
)

FUNCTION_DECL = re.compile(
    r'\bfunction\b\s*\*?\s*([A-Za-z_$][A-Za-z0-9_$]*)?\s*(?:<[^>\n]*>)?\s*\('
)
METHOD_DECL = re.compile(
    r'(?:^|[;}\n])\s*(?:static\s+)?(?:async\s+)?(?:get\s+|set\s+)?'
    r'([A-Za-z_$][A-Za-z0-9_$]*)\s*(?:<[^>\n]*>)?\s*\('
)
ARROW_DECL = re.compile(r'=>\s*\{')
RESERVED_NAMES = frozenset((
    'if', 'for', 'while', 'switch', 'catch', 'with', 'do', 'try', 'else',
    'finally', 'function', 'return', 'await', 'yield', 'throw', 'new',
    'typeof', 'void', 'delete', 'in', 'of', 'case', 'default', 'class',
))


def _function_record(name: str, start: int, brace: int, pairs: dict[int, int],
                     starts: list[int]) -> dict[str, object] | None:
    end = pairs.get(brace)
    if end is None:
        return None
    start_line = line_number(starts, start)
    end_line = line_number(starts, end)
    return {
        'name': name,
        'start_line': start_line,
        'end_line': end_line,
        'lines': end_line - start_line + 1,
        'offset': start,
        'body_start': brace,
        'body_end': end,
    }


def _type_brace_is_literal(clean: str, brace: int) -> bool:
    previous = brace - 1
    while previous >= 0 and clean[previous].isspace():
        previous -= 1
    return previous < 0 or clean[previous] in ':|&<,(=['


def _type_end(clean: str, pairs: dict[int, int], cursor: int) -> int | None:
    angle = 0
    while cursor < len(clean):
        character = clean[cursor]
        if character in '([{':
            if character == '{' and angle == 0 and not _type_brace_is_literal(clean, cursor):
                return cursor
            end = pairs.get(cursor)
            if end is None:
                return None
            cursor = _next_nonspace(clean, end + 1)
            continue
        if character == '<':
            angle += 1
        elif character == '>' and clean[cursor - 1] != '=':
            angle = max(0, angle - 1)
        elif character in ';)]}' and angle == 0:
            return None
        cursor += 1
    return None


def _block_after_paren(clean: str, pairs: dict[int, int], close: int) -> int | None:
    cursor = _next_nonspace(clean, close + 1)
    if cursor >= len(clean):
        return None
    if clean[cursor] == '{':
        return cursor
    if clean[cursor] != ':':
        return None
    return _type_end(clean, pairs, _next_nonspace(clean, cursor + 1))


def _named_functions(clean: str, pairs: dict[int, int],
                     starts: list[int]) -> list[dict[str, object]]:
    records = []
    for match in FUNCTION_DECL.finditer(clean):
        open_paren = match.end() - 1
        close = pairs.get(open_paren)
        if close is None:
            continue
        brace = _block_after_paren(clean, pairs, close)
        if brace is None:
            continue
        name = match.group(1) or '(anonymous)'
        record = _function_record(name, match.start(), brace, pairs, starts)
        if record:
            records.append(record)
    return records


def _method_functions(clean: str, pairs: dict[int, int],
                      starts: list[int]) -> list[dict[str, object]]:
    records = []
    for match in METHOD_DECL.finditer(clean):
        name = match.group(1)
        if name in RESERVED_NAMES:
            continue
        open_paren = match.end() - 1
        close = pairs.get(open_paren)
        if close is None:
            continue
        brace = _block_after_paren(clean, pairs, close)
        if brace is None:
            continue
        record = _function_record(name, match.start(1), brace, pairs, starts)
        if record:
            records.append(record)
    return records


def _arrow_start(clean: str, offset: int) -> int:
    cursor = offset
    while cursor > 0 and clean[cursor - 1] not in ';{}':
        cursor -= 1
    while cursor < offset and clean[cursor].isspace():
        cursor += 1
    return cursor


def _arrow_functions(clean: str, pairs: dict[int, int],
                     starts: list[int]) -> list[dict[str, object]]:
    records = []
    for match in ARROW_DECL.finditer(clean):
        brace = match.end() - 1
        if brace >= len(clean) or clean[brace] != '{':
            continue
        start = _arrow_start(clean, match.start())
        record = _function_record('(arrow)', start, brace, pairs, starts)
        if record:
            records.append(record)
    return records


def _deduplicate(records: list[dict[str, object]]) -> list[dict[str, object]]:
    seen: set[tuple[object, ...]] = set()
    unique = []
    for record in records:
        key = (record['name'], record['offset'], record['end_line'])
        if key not in seen:
            seen.add(key)
            unique.append(record)
    return sorted(unique, key=lambda item: (item['offset'], item['name']))


def js_metrics(source: str) -> dict[str, object]:
    clean = mask_js(source)
    pairs, errors = bracket_pairs(clean)
    starts = line_index(source)
    functions = _deduplicate([
        *_named_functions(clean, pairs, starts),
        *_method_functions(clean, pairs, starts),
        *_arrow_functions(clean, pairs, starts),
    ])
    from code_js_lex import js_nesting
    return {
        'clean': clean,
        'pairs': pairs,
        'syntax_errors': errors,
        'functions': functions,
        'nesting': js_nesting(clean, pairs),
    }
