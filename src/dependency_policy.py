"""Compare normalized manifest and lock fixtures against exact dependency reviews."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path

from config import load_config
from tooling_policy import check_tooling

# The portable runtime declares no package dependencies. Node built-ins and the
# Workers platform module are allowed only in host adapters; engineering packages
# use local modules.
RUNTIME_BUILTINS = frozenset({'node:crypto', 'node:fs', 'node:child_process', 'cloudflare:workers'})
RUNTIME_MANIFESTS = (
    'pyproject.toml', 'setup.py', 'setup.cfg', 'Pipfile*', 'requirements*.txt',
    'package-lock.json', 'npm-shrinkwrap.json', 'yarn.lock', 'pnpm-lock.yaml',
)
RUNTIME_DEPENDENCY_KEYS = (
    'dependencies', 'devDependencies', 'optionalDependencies',
    'peerDependencies', 'bundledDependencies', 'overrides',
)
STATIC_IMPORT = re.compile(
    r"^\s*(?:import|export)\s+(?:[^;\n]*?\s+from\s+)?['\"]([^'\"]+)['\"]",
    re.MULTILINE,
)
DYNAMIC_IMPORT = re.compile(r"\bimport\s*\(\s*['\"]([^'\"]+)['\"]\s*\)")


def _package_findings(root: Path) -> list[str]:
    findings = []
    package_path = root / 'package.json'
    try:
        package = json.loads(package_path.read_text(encoding='utf-8'))
        if (not isinstance(package, dict) or package.get('private') is not True
                or package.get('type') != 'module'):
            findings.append('DEP-RUNTIME-PACKAGE package.json: expected private module')
        for key in RUNTIME_DEPENDENCY_KEYS:
            if package.get(key):
                findings.append(f'DEP-RUNTIME-DEPENDENCY package.json:{key}')
    except (OSError, ValueError) as error:
        findings.append(f'DEP-RUNTIME-PACKAGE package.json: {error}')
    return findings


def _manifest_findings(root: Path, config: dict) -> list[str]:
    findings = []
    for entry in config['dependencies']['manifest_roots']:
        directory = root if entry == '.' else root / entry
        for pattern in RUNTIME_MANIFESTS:
            findings.extend(
                f'DEP-RUNTIME-MANIFEST {path.relative_to(root)}'
                for path in directory.glob(pattern)
            )
    return findings


def _allowed_import(path: Path, specifier: str, area: str, root_resolved: Path, config: dict) -> bool:
    if specifier.startswith(('.', '/')):
        resolved = (path.parent / specifier).resolve()
        return resolved.is_relative_to(root_resolved) and resolved.is_file()
    builtins = set(config['dependencies']['runtime_builtins'])
    return area in config['dependencies']['builtin_roots'] and specifier in builtins


def _import_findings(path: Path, area: str, root: Path, root_resolved: Path, config: dict) -> list[str]:
    label = path.relative_to(root).as_posix()
    try:
        source = path.read_text(encoding='utf-8')
    except (OSError, UnicodeError) as error:
        return [f'DEP-RUNTIME-INPUT {label}: {error}']
    findings = []
    for pattern in (STATIC_IMPORT, DYNAMIC_IMPORT):
        for match in pattern.finditer(source):
            specifier = match.group(1)
            if _allowed_import(path, specifier, area, root_resolved, config):
                continue
            line = source.count('\n', 0, match.start()) + 1
            findings.append(f'DEP-RUNTIME-IMPORT {label}:{line}: {specifier}')
    return findings


def check_factory_runtime(root, config=None):
    resolved = config or load_config()
    root = Path(root)
    root_resolved = root.resolve()
    findings = _package_findings(root) + _manifest_findings(root, resolved) + check_tooling(root, resolved)
    for area in resolved['dependencies']['runtime_roots']:
        for path in sorted((root / area).rglob('*.ts')):
            findings.extend(_import_findings(path, area, root, root_resolved, resolved))
    return sorted(set(findings))

NAME = re.compile(r'[a-z][a-z0-9_-]*')
PIN = re.compile(r'[0-9][0-9A-Za-z.+!-]*')
INTEGRITY = re.compile(r'[0-9a-f]{64}')


@dataclass(frozen=True)
class Direct:
    name: str
    version: str
    scope: str


@dataclass(frozen=True)
class Package:
    name: str
    version: str
    source: str
    integrity: str
    requires: tuple[str, ...]
    lifecycle: tuple[str, ...] = ()


@dataclass(frozen=True)
class Snapshot:
    manifest: tuple[Direct, ...]
    lock: tuple[Package, ...]


@dataclass(frozen=True)
class Review:
    package: Package
    direct: Direct | None
    boundary: str
    owner: str
    reason: str
    alternatives: str
    removal: str
    allow_lifecycle: bool = False


def index(snapshot, approved_sources):
    manifest = {item.name: item for item in snapshot.manifest}
    packages = {item.name: item for item in snapshot.lock}
    if len(manifest) != len(snapshot.manifest) or len(packages) != len(snapshot.lock):
        return manifest, packages, {'DEP-DUPLICATE'}
    findings = set()
    for name, item in manifest.items():
        if item.scope not in {'runtime', 'build'}:
            findings.add(f'DEP-SCOPE {name}')
        if name in packages and item.version != packages[name].version:
            findings.add(f'DEP-PIN {name}')
    for name, package in packages.items():
        if (not NAME.fullmatch(name) or not PIN.fullmatch(package.version)
                or not INTEGRITY.fullmatch(package.integrity)):
            findings.add(f'DEP-IDENTITY {name}')
        if package.source not in approved_sources:
            findings.add(f'DEP-SOURCE {name}')
        findings.update(
            f'DEP-LOCK-MISSING {dependency}'
            for dependency in package.requires if dependency not in packages
        )
    findings.update(_traversal_findings(manifest, packages))
    return manifest, packages, findings


def _traversal_findings(manifest, packages):
    findings = set()
    seen, pending = set(), list(manifest)
    while pending:
        name = pending.pop()
        if name not in seen:
            seen.add(name)
            if name not in packages:
                findings.add(f'DEP-LOCK-MISSING {name}')
            else:
                pending.extend(packages[name].requires)
    findings.update(f'DEP-UNREACHABLE {name}' for name in packages.keys() - seen)
    return findings


def assess_dependencies(baseline, candidate, reviews, *, approved_sources):
    old_direct, old_packages, baseline_errors = index(baseline, approved_sources)
    direct, packages, findings = index(candidate, approved_sources)
    if baseline_errors or findings:
        return sorted(findings | {f'DEP-BASELINE {finding}' for finding in baseline_errors})
    for name, package in packages.items():
        declaration = direct.get(name)
        if package == old_packages.get(name) and declaration == old_direct.get(name):
            continue
        exact = [review for review in reviews if review.package == package and review.direct == declaration]
        if declaration is None:
            boundaries = {'adapter', 'build'}
        else:
            boundaries = {'build' if declaration.scope == 'build' else 'adapter'}
        if len(exact) != 1 or exact[0].boundary not in boundaries or not all(
            value.strip() for value in (exact[0].owner, exact[0].reason, exact[0].alternatives, exact[0].removal)
        ):
            findings.add(f'DEP-REVIEW {name}')
        elif package.lifecycle and not exact[0].allow_lifecycle:
            findings.add(f'DEP-LIFECYCLE {name}')
    return sorted(findings)
