"""Pinned development-tooling review and lockfile checks."""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

from config import load_config

APPROVED_DEV_DEPENDENCIES = {
    '@biomejs/biome': '2.6.12',
    '@types/node': '24.19.5',
    'typescript': '7.1.2',
}
APPROVED_MANIFEST = {
    'name': 'dark-factory-tooling',
    'private': True,
    'type': 'module',
    'engines': {'node': '>=24'},
    'devDependencies': APPROVED_DEV_DEPENDENCIES,
}
APPROVED_LOCK_DIGEST = 'sha256:7f5fb33df68e077708917105fddf6d0e4cb0bed16f0b788ecb30eef9ab99207b'
PACKAGE_KEY = re.compile(r'^node_modules/(?:@[a-z0-9][a-z0-9._-]*/)?[a-z0-9][a-z0-9._-]*$')
VERSION = re.compile(r'^\d+\.\d+\.\d+(?:-[0-9A-Za-z.-]+)?(?:\+[0-9A-Za-z.-]+)?$')
INTEGRITY = re.compile(r'^sha512-[A-Za-z0-9+/]+={0,2}$')
REGISTRY = 'https://registry.npmjs.org/'


def _read_json(path):
    try:
        return json.loads(path.read_text(encoding='utf-8')), None
    except (OSError, ValueError) as error:
        return None, str(error)


def _tooling(config):
    return (config or load_config())['dependencies']['tooling']


def _manifest_findings(root, config):
    rules = _tooling(config)
    relative = f"{rules['directory']}/package.json"
    path = root / relative
    manifest, error = _read_json(path)
    if error is not None:
        return [f'DEP-TOOLING-MANIFEST {relative}: {error}']
    if manifest != rules['approved_manifest']:
        return [f'DEP-TOOLING-MANIFEST {relative}: expected reviewed manifest']
    return []


def _package_findings(key, entry, rules):
    label = f"DEP-TOOLING-LOCK {rules['directory']}/package-lock.json: {key}"
    if not PACKAGE_KEY.fullmatch(key) or not isinstance(entry, dict):
        return [f'{label}: invalid package entry']
    findings = []
    version = entry.get('version')
    if not isinstance(version, str) or not VERSION.fullmatch(version):
        findings.append(f'{label}: invalid version')
    if not str(entry.get('resolved', '')).startswith(rules['registry']):
        findings.append(f'{label}: unapproved source')
    if not INTEGRITY.fullmatch(str(entry.get('integrity', ''))):
        findings.append(f'{label}: missing integrity')
    if entry.get('dev') is not True:
        findings.append(f'{label}: not development-only')
    if entry.get('hasInstallScript') is True or entry.get('link') is True:
        findings.append(f'{label}: disallowed lifecycle or link')
    return findings


def _lock_shape_findings(lock, rules):
    findings = []
    manifest = rules['approved_manifest']
    label = f"{rules['directory']}/package-lock.json"
    expected_root = {
        'name': manifest['name'],
        'engines': manifest['engines'],
        'devDependencies': manifest['devDependencies'],
    }
    if lock.get('lockfileVersion') != 3 or lock.get('name') != manifest['name']:
        findings.append(f'DEP-TOOLING-LOCK {label}: invalid lock header')
    packages = lock.get('packages')
    if not isinstance(packages, dict) or packages.get('') != expected_root:
        findings.append(f'DEP-TOOLING-LOCK {label}: invalid root entry')
        return findings
    for key, entry in sorted(packages.items()):
        if key:
            findings.extend(_package_findings(key, entry, rules))
    for name, version in sorted(manifest['devDependencies'].items()):
        entry = packages.get(f'node_modules/{name}')
        if not isinstance(entry, dict) or entry.get('version') != version:
            findings.append(f'DEP-TOOLING-LOCK-MISSING {label}: {name}')
    return findings


def check_tooling(root, config=None):
    rules = _tooling(config)
    root = Path(root)
    manifest_findings = _manifest_findings(root, config)
    if manifest_findings:
        return manifest_findings
    relative = f"{rules['directory']}/package-lock.json"
    path = root / relative
    try:
        raw = path.read_bytes()
    except OSError as error:
        return [f'DEP-TOOLING-LOCK {relative}: {error}']
    digest = f'sha256:{hashlib.sha256(raw).hexdigest()}'
    if digest != rules['lock_digest']:
        return [f'DEP-TOOLING-LOCK-DIGEST {relative}']
    lock, error = _read_json(path)
    if error is not None:
        return [f'DEP-TOOLING-LOCK {relative}: {error}']
    return sorted(set(_lock_shape_findings(lock, rules)))
