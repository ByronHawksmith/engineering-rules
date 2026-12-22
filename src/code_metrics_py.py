"""Python AST metrics for file, function, nesting, and naming checks."""

from __future__ import annotations

import ast
import re

FUNCTION_NODES = (ast.FunctionDef, ast.AsyncFunctionDef)
CONTROL_NODES = tuple(
    node for node in (
        ast.If, ast.For, ast.AsyncFor, ast.While, ast.With, ast.AsyncWith,
        ast.Try, getattr(ast, 'Match', ast.Try),
    ) if node is not None
)
FUNCTION_NAME = re.compile(r'^[a-z_][a-z0-9_]*$')
CLASS_NAME = re.compile(r'^[A-Z][A-Za-z0-9]*$')
ALLOWED_METHOD_NAMES = frozenset(('setUp', 'tearDown', 'setUpClass', 'tearDownClass'))


def _function_metrics(tree: ast.AST) -> list[dict[str, object]]:
    functions = []
    for node in ast.walk(tree):
        if not isinstance(node, FUNCTION_NODES):
            continue
        end_line = getattr(node, 'end_lineno', node.lineno)
        functions.append({
            'name': node.name,
            'start_line': node.lineno,
            'end_line': end_line,
            'lines': end_line - node.lineno + 1,
            'kind': 'method' if isinstance(getattr(node, 'parent', None), ast.ClassDef) else 'function',
        })
    return functions


def _mark_parents(tree: ast.AST) -> None:
    for parent in ast.walk(tree):
        for child in ast.iter_child_nodes(parent):
            child.parent = parent


def _nesting(node: ast.AST, depth: int = 0) -> int:
    maximum = depth
    for child in ast.iter_child_nodes(node):
        next_depth = depth + 1 if isinstance(child, CONTROL_NODES) else depth
        maximum = max(maximum, _nesting(child, next_depth))
    return maximum


def _naming_findings(tree: ast.AST, path: str) -> list[str]:
    findings = []
    for node in ast.walk(tree):
        if isinstance(node, FUNCTION_NODES):
            if node.name in ALLOWED_METHOD_NAMES:
                continue
            if not FUNCTION_NAME.match(node.name):
                findings.append(f'CODE-NAME {path}:{node.lineno}: function {node.name} must be snake_case')
        elif isinstance(node, ast.ClassDef) and not CLASS_NAME.match(node.name):
            findings.append(f'CODE-NAME {path}:{node.lineno}: class {node.name} must be PascalCase')
    return findings


def py_metrics(source: str, path: str) -> dict[str, object]:
    try:
        tree = ast.parse(source, filename=path)
    except SyntaxError as error:
        return {
            'syntax': [f'CODE-SYNTAX {path}:{error.lineno}: {error.msg}'],
            'functions': [],
            'nesting': 0,
            'naming': [],
        }
    _mark_parents(tree)
    return {
        'syntax': [],
        'functions': _function_metrics(tree),
        'nesting': _nesting(tree),
        'naming': _naming_findings(tree, path),
    }
