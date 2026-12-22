"""Narrow, deterministic repository security baseline checks. No network or credentials."""

from __future__ import annotations

import re
import subprocess
from pathlib import Path

from config import load_config

SKIP_DIRS = {'.git', '.agents', 'node_modules', '__pycache__', '.venv', 'venv'}
SECRET_NAMES = {'.env', 'id_rsa', 'id_ed25519', 'credentials.json', 'secrets.yaml', 'secrets.yml'}
SECRET_SUFFIXES = ('.pem', '.p12', '.pfx', '.key')
SECRET_PATTERNS = (
    ('SECRET-PRIVATE-KEY', re.compile(r'-----BEGIN (?:RSA |EC |DSA |OPENSSH |SERVICE ACCOUNT )?PRIVATE KEY-----')),
    ('SECRET-GITHUB-TOKEN', re.compile(r'\b(?:gh[pousr]_[A-Za-z0-9]{36,}|github_pat_[A-Za-z0-9_]{60,})\b')),
    ('SECRET-AWS-ACCESS-KEY', re.compile(r'\bAKIA[0-9A-Z]{16}\b')),
    ('SECRET-SLACK-TOKEN', re.compile(r'\bxox[baprs]-[A-Za-z0-9-]{10,}\b')),
    ('SECRET-STRIPE-KEY', re.compile(r'\bsk_(?:live|test)_[A-Za-z0-9]{16,}\b')),
)
ACTION_PIN = re.compile(r'@[0-9a-f]{40}(?:\s|$)')


def repository_files(root: Path, config: dict | None = None) -> list[Path]:
    root = root.resolve()
    skip_dirs = set((config or load_config())['security']['skip_dirs'])
    try:
        completed = subprocess.run(
            ['git', 'ls-files', '-z'], cwd=root, check=True, capture_output=True, timeout=10,
        )
        names = [name for name in completed.stdout.decode('utf-8').split('\0') if name]
        return [root / name for name in sorted(names) if (root / name).is_file()]
    except (OSError, subprocess.SubprocessError, UnicodeError):
        pass
    files = []
    for path in sorted(root.rglob('*')):
        relative = path.relative_to(root)
        if any(part in skip_dirs for part in relative.parts):
            continue
        if path.is_file():
            files.append(path)
    return files


def is_secret_filename(name: str) -> bool:
    lower = name.lower()
    if lower in SECRET_NAMES:
        return True
    if lower.startswith('.env.') and lower not in {'.env.example', '.env.sample', '.env.template'}:
        return True
    return lower.endswith(SECRET_SUFFIXES)


def check_secrets(root: Path, config: dict | None = None) -> list[str]:
    root = root.resolve()
    findings = []
    for path in repository_files(root, config):
        try:
            label = path.relative_to(root).as_posix()
        except ValueError:
            findings.append(f'SECRET-READ {path}: file is outside repository root')
            continue
        if is_secret_filename(path.name):
            findings.append(f'SECRET-FILE {label}')
        try:
            text = path.read_bytes().decode('utf-8', errors='ignore')
        except OSError as error:
            findings.append(f'SECRET-READ {label}: {error}')
            continue
        for line_number, line in enumerate(text.splitlines(), start=1):
            for code, pattern in SECRET_PATTERNS:
                if pattern.search(line):
                    findings.append(f'{code} {label}:{line_number}')
    return sorted(set(findings))


def _permissions_update(raw, stripped, seen, active, block):
    if raw == 'permissions:':
        return True, True
    if active and raw.startswith((' ', '\t')):
        block.append(stripped)
        return seen, active
    if active:
        return seen, False
    return seen, active


def _workflow_line_findings(label, line_number, stripped, findings):
    item = stripped[2:].strip() if stripped.startswith('- ') else stripped
    if item.startswith('uses:'):
        value = item.split('uses:', 1)[1].strip().split(' #', 1)[0].strip()
        if not value.startswith('./') and not ACTION_PIN.search(value):
            findings.append(f'WORKFLOW-PIN {label}:{line_number}')
    if re.search(r'\bpull_request_target\b', item):
        findings.append(f'WORKFLOW-TRIGGER {label}:{line_number}')
    if item == 'persist-credentials: true':
        findings.append(f'WORKFLOW-CREDENTIALS {label}:{line_number}')


def _scan_workflow(label, text):
    findings = []
    seen = False
    active = False
    block = []
    for line_number, raw in enumerate(text.splitlines(), start=1):
        stripped = raw.strip()
        if not stripped or stripped.startswith('#'):
            continue
        seen, active = _permissions_update(raw, stripped, seen, active, block)
        if raw == 'permissions:':
            continue
        _workflow_line_findings(label, line_number, stripped, findings)
    if not seen:
        findings.append(f'WORKFLOW-PERMISSIONS {label}: missing top-level permissions')
    elif 'contents: read' not in block or any('write' in item for item in block):
        findings.append(f'WORKFLOW-PERMISSIONS {label}: expected read-only permissions')
    return findings


def _workflow_findings(path, root):
    label = path.relative_to(root).as_posix()
    try:
        text = path.read_text(encoding='utf-8')
    except (OSError, UnicodeError) as error:
        return [f'WORKFLOW-READ {label}: {error}']
    return _scan_workflow(label, text)


def check_workflows(root: Path, config: dict | None = None) -> list[str]:
    root = root.resolve()
    workflow_relative = (config or load_config())['security']['workflow_directory']
    directory = root / workflow_relative
    if not directory.is_dir():
        return [f'WORKFLOW-MISSING {workflow_relative}']
    files = sorted([*directory.glob('*.yml'), *directory.glob('*.yaml')])
    if not files:
        return [f'WORKFLOW-MISSING {workflow_relative}/*.yml']
    findings = []
    for path in files:
        findings.extend(_workflow_findings(path, root))
    return sorted(set(findings))

def check_security_baseline(root: Path, config: dict | None = None) -> list[str]:
    return sorted(set(check_secrets(root, config) + check_workflows(root, config)))
