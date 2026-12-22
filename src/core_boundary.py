"""Check explicit imports and effect entry points in the factory's pure core."""

import ast

ALLOWED_IMPORTS = frozenset({"__future__", "dataclasses", "enum"})
FORBIDDEN_NAMES = frozenset({"__import__", "compile", "eval", "exec", "input", "open", "print"})


def import_entries(node):
    if isinstance(node, ast.Import):
        return [alias.name for alias in node.names]
    if isinstance(node, ast.ImportFrom):
        return ["." * node.level + (node.module or "")]
    return []


def check_core(source, *, local_modules=()):
    try:
        tree = ast.parse(source)
    except SyntaxError as error:
        return [f"ARCH-CORE-SYNTAX line {error.lineno}: {error.msg}"]

    findings = []
    for node in ast.walk(tree):
        for module in import_entries(node):
            if module not in ALLOWED_IMPORTS and module not in local_modules:
                findings.append((node.lineno, "ARCH-CORE-IMPORT", module))
        if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Load) and node.id in FORBIDDEN_NAMES:
            findings.append((node.lineno, "ARCH-CORE-EFFECT", node.id))
    return [f"{code} line {line}: {name}" for line, code, name in sorted(findings)]
