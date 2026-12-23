"""Deterministic feature-slice structure checks for TypeScript outputs."""

from __future__ import annotations

from pathlib import Path
import re

from config import load_config

SLICE_NAME = re.compile(r'^[a-z][a-z0-9]*(?:-[a-z0-9]+)*$')
TS_SUFFIX = '.ts'


def _settings(config: dict | None) -> dict:
    return (config or load_config()).get('feature-slices') or {}


def _direct_ts(directory: Path) -> set[str]:
    if not directory.is_dir():
        return set()
    return {path.name for path in directory.iterdir() if path.is_file() and path.suffix == TS_SUFFIX}


def _test_findings(
    root: Path,
    tests_root: str,
    adapter_roots: list[str],
    feature: str,
    use_case: str,
) -> list[str]:
    findings = []
    app_test = root / tests_root / 'application' / feature / f'{use_case}.test.ts'
    if not app_test.is_file():
        findings.append(f'FEATURE-MISSING-TEST {app_test.relative_to(root).as_posix()}')
    for adapter in adapter_roots:
        source = root / adapter / feature / f'{use_case}.ts'
        if not source.is_file():
            findings.append(f'FEATURE-MISSING-ADAPTER {source.relative_to(root).as_posix()}')
            continue
        tail = adapter[len('src/'):] if adapter.startswith('src/') else adapter
        test = root / tests_root / tail / feature / f'{use_case}.test.ts'
        if not test.is_file():
            findings.append(f'FEATURE-MISSING-TEST {test.relative_to(root).as_posix()}')
    return findings


def _slice_file_findings(slice_dir: Path, root: Path) -> list[str]:
    names = _direct_ts(slice_dir)
    has_command = 'command.ts' in names
    has_query = 'query.ts' in names
    findings = []
    label = slice_dir.relative_to(root).as_posix()
    if has_command and has_query:
        findings.append(f'FEATURE-CONFLICTING-COMMAND-QUERY {label}')
    elif not has_command and not has_query:
        findings.append(f'FEATURE-MISSING-COMMAND-OR-QUERY {label}')
    if 'handler.ts' not in names:
        findings.append(f'FEATURE-MISSING-HANDLER {label}/handler.ts')
    if has_command and 'validator.ts' not in names:
        findings.append(f'FEATURE-MISSING-VALIDATOR {label}/validator.ts')
    allowed = {'handler.ts', 'command.ts', 'query.ts', 'validator.ts'} if has_command or has_query else set()
    if has_query and 'validator.ts' in names:
        allowed.discard('validator.ts')
    for name in sorted(names - allowed):
        findings.append(f'FEATURE-UNEXPECTED-FILE {(slice_dir / name).relative_to(root).as_posix()}')
    return findings


def _domain_findings(root: Path, domain_root: str, tests_root: str, feature: str) -> list[str]:
    directory = root / domain_root / feature
    findings = []
    if not directory.is_dir() or not any(directory.rglob('*.ts')):
        findings.append(f'FEATURE-MISSING-DOMAIN {directory.relative_to(root).as_posix()}')
    tests = root / tests_root / 'domain' / feature
    if not tests.is_dir() or not any(tests.rglob('*.test.ts')):
        findings.append(f'FEATURE-MISSING-TEST {tests.relative_to(root).as_posix()}')
    return findings


def _use_case_findings(
    root: Path,
    slice_dir: Path,
    feature: str,
    settings: dict,
    adapter_roots: list[str],
) -> list[str]:
    findings = _slice_file_findings(slice_dir, root)
    use_case = slice_dir.name
    if not SLICE_NAME.fullmatch(use_case):
        findings.append(f'FEATURE-BAD-NAME {slice_dir.relative_to(root).as_posix()}')
    findings.extend(_test_findings(root, settings['tests_root'], adapter_roots, feature, use_case))
    return findings


def _feature_findings(root: Path, application: Path, feature_dir: Path, settings: dict) -> list[str]:
    feature = feature_dir.name
    findings = []
    if not SLICE_NAME.fullmatch(feature):
        findings.append(f'FEATURE-BAD-NAME {feature_dir.relative_to(root).as_posix()}')
    for path in sorted(feature_dir.iterdir()):
        if path.is_file() and path.suffix == TS_SUFFIX:
            findings.append(f'FEATURE-UNEXPECTED-FILE {path.relative_to(root).as_posix()}')
    slices = sorted(path for path in feature_dir.iterdir() if path.is_dir())
    if not slices:
        findings.append(f'FEATURE-MISSING-COMMAND-OR-QUERY {feature_dir.relative_to(root).as_posix()}')
    for slice_dir in slices:
        findings.extend(
            _use_case_findings(root, slice_dir, feature, settings, settings['adapter_roots'])
        )
    return findings


def check_feature_slices(root: Path, config: dict | None = None) -> list[str]:
    root = Path(root).resolve()
    settings = _settings(config)
    if not settings:
        return []
    settings = {
        'application_root': str(settings.get('application_root', 'src/application')),
        'domain_root': str(settings.get('domain_root', 'src/domain')),
        'tests_root': str(settings.get('tests_root', 'tests')),
        'adapter_roots': [str(value).strip('/') for value in settings.get('adapter_roots', [])],
    }
    application = root / settings['application_root']
    findings = [] if application.is_dir() else [f'FEATURE-MISSING-ROOT {settings["application_root"]}']
    if not application.is_dir():
        return findings
    features = sorted(path for path in application.iterdir() if path.is_dir())
    for feature_dir in features:
        findings.extend(_feature_findings(root, application, feature_dir, settings))
        findings.extend(_domain_findings(root, settings['domain_root'], settings['tests_root'], feature_dir.name))
    return sorted(set(findings))
