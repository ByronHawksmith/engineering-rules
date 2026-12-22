"""Small structural scanner for JavaScript-family source files.

This is intentionally not a JavaScript parser. It masks comments and literals so
brace and parenthesis matching is reliable enough for repository size checks.
"""

from __future__ import annotations

from bisect import bisect_right
import re

IDENTIFIER = re.compile(r'[A-Za-z_$][A-Za-z0-9_$]*')
NUMBER = re.compile(r'[0-9][0-9A-Za-z_.]*')
CONTROL = re.compile(r'\b(if|for|while|switch|catch|with|do|try|else|finally)\b')
CONDITION_CONTROLS = frozenset(('if', 'for', 'while', 'switch', 'catch', 'with'))
BLOCK_CONTROLS = frozenset(('do', 'try', 'else', 'finally'))
REGEX_PREFIX_CHARS = frozenset('([{:;,=!?&|+-*%^~<>')
REGEX_PREFIX_WORDS = frozenset((
    'return', 'case', 'throw', 'typeof', 'void', 'delete', 'in', 'of',
    'instanceof', 'new', 'else', 'do', 'yield', 'await',
))
OPENERS = {'(': ')', '[': ']', '{': '}'}
CLOSERS = {value: key for key, value in OPENERS.items()}


def _blank(text: str, output: list[str], start: int, end: int) -> None:
    for index in range(start, min(end, len(text))):
        if text[index] != '\n':
            output[index] = ' '


def _skip_comment(text: str, output: list[str], index: int) -> int:
    if text.startswith('//', index):
        end = text.find('\n', index)
        end = len(text) if end < 0 else end
    else:
        end = text.find('*/', index + 2)
        end = len(text) if end < 0 else end + 2
    _blank(text, output, index, end)
    return end


def _skip_quoted(text: str, output: list[str], index: int, quote: str) -> int:
    cursor = index + 1
    while cursor < len(text):
        char = text[cursor]
        if char == '\\':
            cursor += 2
            continue
        cursor += 1
        if char == quote:
            break
    _blank(text, output, index, cursor)
    return cursor


def _regex_allowed(last: str) -> bool:
    return last == '' or last in REGEX_PREFIX_CHARS or last in REGEX_PREFIX_WORDS


def _skip_regex(text: str, output: list[str], index: int) -> int:
    cursor = index + 1
    in_class = False
    while cursor < len(text) and text[cursor] != '\n':
        char = text[cursor]
        if char == '\\':
            cursor += 2
            continue
        if char == '[':
            in_class = True
        elif char == ']':
            in_class = False
        elif char == '/' and not in_class:
            cursor += 1
            break
        cursor += 1
    _blank(text, output, index, cursor)
    return cursor


def _consume_pattern(source: str, index: int, pattern: re.Pattern[str]) -> int:
    match = pattern.match(source, index)
    return match.end() if match else index + 1


def _mask_step(source: str, output: list[str], cursor: int, last: str) -> tuple[int, str]:
    char = source[cursor]
    if char.isspace():
        return cursor + 1, last
    if char == '/' and source[cursor + 1:cursor + 2] in ('/', '*'):
        return _skip_comment(source, output, cursor), last
    if char in ('"', "'", '`'):
        return _skip_quoted(source, output, cursor, char), 'v'
    if char == '/' and _regex_allowed(last):
        return _skip_regex(source, output, cursor), 'v'
    if char.isalpha() or char in '_$':
        end = _consume_pattern(source, cursor, IDENTIFIER)
        return end, source[cursor:end]
    if char.isdigit():
        return _consume_pattern(source, cursor, NUMBER), 'v'
    return cursor + 1, char


def mask_js(source: str) -> str:
    """Replace comments and literal bodies with spaces while keeping newlines."""
    output = list(source)
    cursor = 0
    last = ''
    while cursor < len(source):
        cursor, last = _mask_step(source, output, cursor, last)
    return ''.join(output)


def bracket_pairs(clean: str) -> tuple[dict[int, int], list[int]]:
    """Match (), [] and {} positions in masked source; return pairs and errors."""
    stack: list[tuple[str, int]] = []
    pairs: dict[int, int] = {}
    errors: list[int] = []
    for index, char in enumerate(clean):
        if char in OPENERS:
            stack.append((char, index))
        elif char in CLOSERS:
            if not stack or stack[-1][0] != CLOSERS[char]:
                errors.append(index)
                continue
            opener, position = stack.pop()
            pairs[position] = index
            pairs[index] = position
    errors.extend(position for _, position in stack)
    return pairs, sorted(set(errors))


def line_index(source: str) -> list[int]:
    return [0] + [index + 1 for index, char in enumerate(source) if char == '\n']


def line_number(starts: list[int], offset: int) -> int:
    return bisect_right(starts, offset)


def _next_nonspace(source: str, index: int) -> int:
    while index < len(source) and source[index].isspace():
        index += 1
    return index


def _control_brace(source: str, keyword: str, index: int, pairs: dict[int, int]) -> int | None:
    cursor = _next_nonspace(source, index)
    if keyword in CONDITION_CONTROLS:
        if cursor >= len(source) or source[cursor] != '(':
            return None
        close = pairs.get(cursor)
        if close is None:
            return None
        cursor = _next_nonspace(source, close + 1)
    if cursor >= len(source) or source[cursor] != '{':
        return None
    return cursor


def control_braces(source: str, pairs: dict[int, int]) -> set[int]:
    markers: set[int] = set()
    for match in CONTROL.finditer(source):
        keyword = match.group(1)
        if keyword not in CONDITION_CONTROLS and keyword not in BLOCK_CONTROLS:
            continue
        if match.start() > 0 and source[match.start() - 1] == '.':
            continue
        marker = _control_brace(source, keyword, match.end(), pairs)
        if marker is not None:
            markers.add(marker)
    return markers


def js_nesting(source: str, pairs: dict[int, int]) -> int:
    markers = control_braces(source, pairs)
    stack: list[bool] = []
    depth = 0
    maximum = 0
    for position, char in enumerate(source):
        if char == '{':
            marker = position in markers
            stack.append(marker)
            if marker:
                depth += 1
                maximum = max(maximum, depth)
        elif char == '}':
            if stack and stack.pop():
                depth -= 1
    return maximum
