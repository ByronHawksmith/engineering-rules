"""Validate that a repository keeps the mandatory rules profile intact."""

from __future__ import annotations

from pathlib import Path

from config import load_config


def _check_settings(config: dict) -> list[str]:
    required = [str(value) for value in config.get('profile', {}).get('required_checks', ())]
    enabled = {str(value) for value in config.get('checks', ())}
    return [f'PROFILE-REQUIRED-CHECK {name}' for name in required if name not in enabled]


def _command_settings(config: dict) -> list[str]:
    required = [str(value) for value in config.get('profile', {}).get('required_commands', ())]
    enabled = {str(entry.get('name', '')) for entry in config.get('commands', ()) if isinstance(entry, dict)}
    return [f'PROFILE-REQUIRED-COMMAND {name}' for name in required if name not in enabled]


def _module_kind_settings(config: dict) -> list[str]:
    required = [str(value) for value in config.get('profile', {}).get('required_module_kinds', ())]
    enabled = {str(value) for value in config.get('module_kinds', {}).get('type_only', ())}
    return [f'PROFILE-MODULE-KINDS {pattern}' for pattern in required if pattern not in enabled]


def _scan_root_settings(config: dict) -> list[str]:
    required = [str(value) for value in config.get('profile', {}).get('required_scan_roots', ())]
    enabled = {str(value) for value in config.get('scan_roots', ())}
    return [f'PROFILE-SCAN-ROOT {name}' for name in required if name not in enabled]


def _baseline_findings(root: Path, config: dict) -> list[str]:
    settings = config.get('profile', {})
    if not settings.get('require_empty_baseline'):
        return []
    relative = str(config.get('code_quality', {}).get('baseline', 'engineering/code-quality-baseline.tsv'))
    path = root / relative
    if not path.is_file():
        return [f'PROFILE-BASELINE {relative}: missing']
    try:
        content = path.read_text(encoding='utf-8')
    except (OSError, UnicodeError) as error:
        return [f'PROFILE-BASELINE {relative}: {error}']
    if content.strip():
        return [f'PROFILE-BASELINE {relative}: must be empty']
    return []


def check_profile(root: Path, config: dict | None = None) -> list[str]:
    root = Path(root).resolve()
    resolved = config or load_config()
    if not resolved.get('profile'):
        return []
    findings = []
    findings.extend(_check_settings(resolved))
    findings.extend(_command_settings(resolved))
    findings.extend(_module_kind_settings(resolved))
    findings.extend(_scan_root_settings(resolved))
    findings.extend(_baseline_findings(root, resolved))
    return sorted(set(findings))
