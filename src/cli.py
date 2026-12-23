"""Command-line runner for configurable and pluggable engineering rules."""

from __future__ import annotations

import importlib.util
from pathlib import Path
import subprocess
import sys
from typing import Callable

from architecture_policy import check_architecture
from code_quality import check_code_quality
from config import load_config
from dependency_policy import check_factory_runtime
from diagrams import check_diagrams
from duplication_policy import check_duplication
from feature_slices import check_feature_slices
from language_policy import check_language
from layout import check_layout
from module_kinds import check_module_kinds
from naming_policy import check_naming
from profile import check_profile
from security_scan import check_security_baseline
from verify import check_documents

Checker = Callable[[Path, dict], list[str]]

CHECKS: dict[str, Checker] = {
    'documents': check_documents,
    'dependencies': check_factory_runtime,
    'security': check_security_baseline,
    'code-quality': lambda root, config: check_code_quality(root, True, config),
    'architecture': check_architecture,
    'naming': check_naming,
    'language': check_language,
    'duplication': check_duplication,
    'module-kinds': check_module_kinds,
    'diagrams': check_diagrams,
    'layout': check_layout,
    'feature-slices': check_feature_slices,
    'profile': check_profile,
}
USAGE = 'usage: cli.py [--root DIR] [--config FILE] [--list-checks]'


def _parse(argv: list[str]) -> dict[str, str | bool]:
    options: dict[str, str | bool] = {'root': '.', 'config': '', 'list': False}
    index = 0
    while index < len(argv):
        item = argv[index]
        if item == '--list-checks':
            options['list'] = True
        elif item in ('--root', '--config') and index + 1 < len(argv):
            index += 1
            options[item[2:]] = argv[index]
        else:
            raise ValueError(USAGE)
        index += 1
    return options


def _load_plugin(spec: str, config_root: Path) -> Callable[[Path, dict], list[str]]:
    if ':' in spec:
        path_text, function_name = spec.rsplit(':', 1)
    else:
        path_text, function_name = spec, 'check'
    path = Path(path_text)
    if not path.is_absolute():
        path = config_root / path
    module_spec = importlib.util.spec_from_file_location(f'engineering_rules_plugin_{path.stem}', path)
    if module_spec is None or module_spec.loader is None:
        raise ValueError(f'cannot load plugin: {spec}')
    module = importlib.util.module_from_spec(module_spec)
    module_spec.loader.exec_module(module)
    checker = getattr(module, function_name, None)
    if not callable(checker):
        raise ValueError(f'plugin missing callable {function_name}: {spec}')
    return checker


def _plugin_findings(root: Path, config: dict) -> list[str]:
    config_root = Path(config.get('_config_root', root))
    findings: list[str] = []
    for spec in config['plugins']:
        checker = _load_plugin(str(spec), config_root)
        result = checker(root, config)
        findings.extend(str(item) for item in (result or []))
    return findings


def _command_findings(root: Path, config: dict) -> list[str]:
    findings: list[str] = []
    for entry in config['commands']:
        name = str(entry['name'])
        command = [str(part) for part in entry['command']]
        try:
            result = subprocess.run(command, cwd=root, check=False)
        except OSError as error:
            findings.append(f'COMMAND-MISSING {name}: {error}')
            continue
        if result.returncode != 0:
            findings.append(f'COMMAND-FAILED {name} exit={result.returncode}')
    return findings


def run(root: Path, config: dict) -> list[str]:
    findings: list[str] = []
    for name in config['checks']:
        if name not in CHECKS:
            findings.append(f'RULES-UNKNOWN-CHECK {name}')
            continue
        findings.extend(CHECKS[name](root, config))
    findings.extend(_plugin_findings(root, config))
    findings.extend(_command_findings(root, config))
    return sorted(set(findings))


def main(argv: list[str] | None = None) -> int:
    try:
        options = _parse(sys.argv[1:] if argv is None else argv)
    except ValueError as error:
        print(str(error), file=sys.stderr)
        return 2
    if options['list']:
        for name in sorted(CHECKS):
            print(name)
        return 0
    config_path = options['config'] or None
    try:
        config = load_config(config_path)
        root = Path(str(options['root'])).resolve()
        findings = run(root, config)
    except (OSError, ValueError) as error:
        print(f'RULES-CONFIG {error}', file=sys.stderr)
        return 1
    if findings:
        print('\n'.join(findings), file=sys.stderr)
        return 1
    print(f"PASS: {len(config['checks'])} rules and {len(config['plugins'])} plugins", flush=True)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
