"""Closed, flat-module Python architecture profile used by bootstrap fixtures."""

import ast

from core_boundary import ALLOWED_IMPORTS, FORBIDDEN_NAMES, check_core, import_entries

EDGES = {
    'core': {'core'},
    'application': {'core', 'application'},
    'adapter': {'core', 'application', 'adapter'},
    'composition': {'core', 'application', 'adapter'},
}
STANDARD = {
    'core': ALLOWED_IMPORTS,
    'application': ALLOWED_IMPORTS | {'typing'},
    'adapter': ALLOWED_IMPORTS | {'typing', 'threading'},
    'composition': ALLOWED_IMPORTS | {'typing'},
}


def cycle(graph):
    visited, active = set(), {}

    def search(module):
        if module in active:
            return [*list(active)[active[module]:], module]
        if module in visited:
            return None
        active[module] = len(active)
        for dependency in sorted(graph[module]):
            found = search(dependency)
            if found is not None:
                return found
        del active[module]
        visited.add(module)
        return None

    for module in sorted(graph):
        found = search(module)
        if found is not None:
            return found
    return None


def _module_tree(name, source, findings):
    try:
        tree = ast.parse(source)
        compile(tree, name, 'exec')
        return tree
    except SyntaxError as error:
        findings.append(f'ARCH-SYNTAX {name}:{error.lineno}: {error.msg}')
        return None


def _import_findings(name, role, node, dep, sources, roles, external, graph, findings):
    location = node.lineno
    if not dep.isidentifier() or (isinstance(node, ast.ImportFrom) and node.names[0].name == '*'):
        findings.append(f'ARCH-DEPENDENCY-UNSUPPORTED {name}:{location}: {dep}')
    elif dep in sources:
        graph[name].add(dep)
        if roles.get(dep) not in EDGES[role]:
            findings.append(
                f'ARCH-DEPENDENCY {name}:{location}: {role} -> {dep} ({roles.get(dep)})'
            )
    elif dep not in external:
        findings.append(f'ARCH-DEPENDENCY-UNRESOLVED {name}:{location}: {dep}')


def _tree_findings(name, role, tree, sources, roles, external, graph, findings):
    for node in ast.walk(tree):
        for dep in import_entries(node):
            _import_findings(name, role, node, dep, sources, roles, external, graph, findings)
        if role != 'core' and isinstance(node, ast.Name) and isinstance(node.ctx, ast.Load):
            if node.id in FORBIDDEN_NAMES - {'open', 'print', 'input'}:
                findings.append(
                    f'ARCH-DEPENDENCY-DYNAMIC {name}:{node.lineno}: {node.id}'
                )


def inspect_architecture(sources, roles, *, adapter_libraries=()):
    findings = [f'ARCH-MODULE-UNDECLARED {name}' for name in sources.keys() - roles.keys()]
    findings += [f'ARCH-MODULE-MISSING {name}' for name in roles.keys() - sources.keys()]
    graph = {name: set() for name in sources}
    for name, source in sorted(sources.items()):
        role = roles.get(name)
        if role is None:
            continue
        if role not in EDGES or not name.isidentifier() or name == '__init__':
            findings.append(f'ARCH-MODULE-UNSUPPORTED {name}: {role}')
            continue
        tree = _module_tree(name, source, findings)
        if tree is None:
            continue
        external = STANDARD[role] | (set(adapter_libraries) if role == 'adapter' else set())
        if role == 'core':
            for message in check_core(source, local_modules=roles):
                code, _, location = message.partition(' line ')
                findings.append(f'{code} {name}:{location}')
        _tree_findings(name, role, tree, sources, roles, external, graph, findings)
    found = cycle(graph)
    if found:
        findings.append(f"ARCH-DEPENDENCY-CYCLE {' -> '.join(found)}")
    return sorted(findings)
