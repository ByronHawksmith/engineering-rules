"""Deterministic role, dependency-direction, slice, cycle, and purity rules."""

from __future__ import annotations

import json
from pathlib import Path
import subprocess

from config import load_config
from import_graph import module_imports, repository_modules


def _architecture(config: dict | None) -> dict:
    return (config or load_config())['architecture']


def module_role(relative: str, config: dict | None = None) -> str:
    for prefix, role in _architecture(config)['role_prefixes']:
        if relative.startswith(prefix):
            return role
    return 'unknown'


def _allow_external(relative: str, role: str, specifier: str, python: bool, config: dict) -> bool:
    rules = _architecture(config)
    if python:
        root_name = specifier.split('.', 1)[0]
        exceptions = rules['python_local_exceptions'].get(relative, ())
        return root_name in rules['python_stdlib'] or specifier in exceptions
    if specifier.startswith('node:'):
        if role == 'adapter':
            return specifier in rules['runtime_builtins']
        return role in rules.get('runtime_builtin_roles', ('orchestration', 'experiment', 'test'))
    if specifier == 'cloudflare:workers':
        return role in ('adapter', 'experiment')
    if specifier == 'cf/config':
        return role == 'experiment' and Path(relative).name == 'cloudflare.config.ts'
    if specifier in rules['experiment_modules']:
        return role == 'experiment'
    return False


def _external_findings(record: dict[str, object], config: dict) -> list[str]:
    relative = str(record['source'])
    role = module_role(relative, config)
    label = f"{relative}:{record['line']}"
    if record['local'] is not None:
        return []
    if record['relative']:
        rules = _architecture(config)
        if role in rules['allow_missing_raw_roles'] and str(record['specifier']).endswith('?raw'):
            return []
        return [f"RULE-IMPORT-UNRESOLVED {label}: {record['specifier']}"]
    if _allow_external(relative, role, str(record['specifier']), bool(record['python']), config):
        return []
    return [f"RULE-IMPORT-EXTERNAL {label}: {record['specifier']} ({role})"]


def _adapter_slice(relative: str, rules: dict) -> str:
    parts = relative.split('/')
    count = int(rules['adapter_slice_parts'])
    index = int(rules['adapter_slice_index'])
    return '/'.join(parts[:count])


def _layer_findings(record: dict[str, object], config: dict) -> list[str]:
    target = record['local']
    if not isinstance(target, str):
        return []
    rules = _architecture(config)
    source = str(record['source'])
    source_role = module_role(source, config)
    target_role = module_role(target, config)
    label = f"{source}:{record['line']}"
    allowed = rules['role_edges'].get(source_role, ())
    if target_role == 'unknown' or target_role not in allowed:
        return [f"RULE-LAYER-IMPORT {label}: {source_role} -> {target} ({target_role})"]
    if source_role == 'adapter' and target_role == 'adapter':
        if _adapter_slice(source, rules) != _adapter_slice(target, rules):
            return [f"RULE-SLICE-IMPORT {label}: {source} -> {target}"]
    return []


def _import_findings(root: Path, config: dict) -> list[str]:
    findings: list[str] = []
    rules = _architecture(config)
    for path in repository_modules(root, config):
        relative = path.relative_to(root.resolve()).as_posix()
        if module_role(relative, config) == 'unknown':
            findings.append(f'RULE-MODULE-ROLE {relative}')
            continue
        in_adapter = relative.startswith(rules['adapter_prefix'])
        min_parts = int(rules['adapter_path_min_parts'])
        if in_adapter and len(relative.split('/')) < min_parts:
            findings.append(f'RULE-ADAPTER-PATH {relative}')
        for record in module_imports(root, path):
            findings.extend(_external_findings(record, config))
            if record['relative'] and record['local'] is None:
                continue
            findings.extend(_layer_findings(record, config))
    return findings


def _runtime_graph(root: Path, config: dict) -> dict[str, set[str]]:
    graph: dict[str, set[str]] = {}
    for path in repository_modules(root, config):
        relative = path.relative_to(root.resolve()).as_posix()
        edges = graph.setdefault(relative, set())
        for record in module_imports(root, path):
            target = record['local']
            if isinstance(target, str) and not record['type_only']:
                edges.add(target)
    return graph


def _cycles(graph: dict[str, set[str]]) -> list[str]:
    findings: list[str] = []
    visited: set[str] = set()
    active: list[str] = []

    def search(node: str) -> None:
        if node in active:
            cycle = active[active.index(node):] + [node]
            findings.append('RULE-IMPORT-CYCLE ' + ' -> '.join(cycle))
            return
        if node in visited:
            return
        active.append(node)
        for dependency in sorted(graph.get(node, ())):
            search(dependency)
        active.pop()
        visited.add(node)

    for node in sorted(graph):
        search(node)
    return sorted(set(findings))


def _js_boundary_findings(root: Path, config: dict) -> list[str]:
    rules = _architecture(config)
    script = Path(__file__).with_name('js_core_boundary.ts')
    command = [
        'node', str(script), str(root),
        json.dumps(rules['pure_prefixes']),
    ]
    result = subprocess.run(command, cwd=root, check=False, capture_output=True, text=True)
    if result.returncode == 0:
        return []
    lines = [line for line in (result.stderr or result.stdout).splitlines() if line.strip()]
    return lines or ['RULE-JS-BOUNDARY engine failed']


def check_architecture(root: Path, config: dict | None = None) -> list[str]:
    root = root.resolve()
    resolved = config or load_config()
    findings = _import_findings(root, resolved)
    findings.extend(_cycles(_runtime_graph(root, resolved)))
    if _architecture(resolved).get('js_boundary'):
        findings.extend(_js_boundary_findings(root, resolved))
    return sorted(set(findings))
