"""Configuration loading and defaults for the engineering rules engine."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

DEFAULT_CONFIG: dict[str, Any] = {
    'format': 'engineering-rules/v1',
    'checks': [
        'documents',
        'dependencies',
        'security',
        'code-quality',
        'architecture',
        'naming',
        'language',
        'duplication',
        'module-kinds',
        'diagrams',
        'layout',
        'feature-slices',
        'profile',
    ],
    'plugins': [],
    'commands': [],
    'scan_roots': ['apps', 'packages', 'scripts', 'tests', 'experiments', 'examples'],
    'documents': {
        'index': 'README.md',
        'paths': ['README.md', 'AGENTS.md', 'docs/*.md'],
        'requirements': 'docs/REQUIREMENTS.md',
        'roadmap': 'docs/ROADMAP.md',
    },
    'code_quality': {
        'baseline': 'scripts/code-quality-baseline.tsv',
        'max_file_lines': 250,
        'max_function_lines': 30,
        'max_line_length': 120,
        'max_nesting': 4,
    },
    'architecture': {
        'pure_prefixes': ['packages/engineering/', 'packages/workflow/', 'packages/schema/'],
        'role_prefixes': [
            ['packages/engineering/', 'pure'],
            ['packages/workflow/', 'pure'],
            ['packages/schema/', 'pure'],
            ['packages/', 'package'],
            ['apps/', 'adapter'],
            ['scripts/', 'orchestration'],
            ['tests/', 'test'],
            ['experiments/', 'experiment'],
            ['examples/', 'example'],
        ],
        'role_edges': {
            'pure': ['pure'],
            'package': ['pure', 'package'],
            'adapter': ['pure', 'package', 'adapter'],
            'orchestration': ['pure', 'package', 'orchestration'],
            'experiment': ['pure', 'package', 'adapter', 'orchestration', 'experiment'],
            'test': ['pure', 'package', 'adapter', 'orchestration', 'experiment', 'test', 'example'],
            'example': ['pure', 'package', 'example'],
        },
        'adapter_prefix': 'apps/',
        'adapter_path_min_parts': 3,
        'adapter_slice_parts': 2,
        'adapter_slice_index': 1,
        'runtime_builtins': ['node:crypto', 'node:fs', 'node:child_process', 'cloudflare:workers'],
        'experiment_modules': ['cloudflare:workers', 'miniflare', 'cf/config', 'vite', '@cloudflare/vite-plugin'],
        'python_stdlib': [
            '__future__', 'argparse', 'ast', 'bisect', 'collections', 'concurrent', 'dataclasses',
            'hashlib', 'json', 'pathlib', 're', 'shutil', 'subprocess', 'sys', 'tempfile',
            'threading', 'typing', 'unittest', 'urllib',
        ],
        'python_local_exceptions': {
            'scripts/probe_inventory.py': ['inventory'],
        },
        'allow_missing_raw_roles': ['experiment'],
        'runtime_builtin_roles': ['orchestration', 'experiment', 'test', 'composition'],
        'js_boundary': False,
    },
    'dependencies': {
        'runtime_roots': ['apps', 'packages'],
        'builtin_roots': ['apps'],
        'manifest_roots': ['.', 'apps', 'packages'],
        'runtime_builtins': ['node:crypto', 'node:fs', 'node:child_process', 'cloudflare:workers'],
        'tooling': {
            'directory': 'tooling',
            'approved_manifest': {
                'name': 'dark-factory-tooling',
                'private': True,
                'type': 'module',
                'engines': {'node': '>=24'},
                'devDependencies': {
                    '@biomejs/biome': '2.6.12',
                    '@types/node': '24.19.5',
                    'typescript': '7.1.2',
                },
            },
            'lock_digest': 'sha256:7f5fb33df68e077708917105fddf6d0e4cb0bed16f0b788ecb30eef9ab99207b',
            'registry': 'https://registry.npmjs.org/',
        },
    },
    'security': {
        'skip_dirs': ['.git', '.agents', 'node_modules', '__pycache__', '.venv', 'venv', '.engineering-rules'],
        'workflow_directory': '.github/workflows',
    },
    'naming': {
        'placeholder_names': [
            'data', 'foo', 'bar', 'baz', 'thing', 'stuff', 'temp', 'tmp', 'val', 'obj',
            'helper', 'helpers', 'util', 'utils', 'common', 'misc', 'service', 'manager',
        ],
        'banned_file_stems': [
            'helper', 'helpers', 'util', 'utils', 'common', 'misc', 'temp', 'tmp', 'data',
        ],
    },
    'duplication': {
        'min_normalized_chars': 80,
    },
    'module_kinds': {
        'roots': [],
        'type_only': [],
        'tooling': 'tooling',
    },
    'diagrams': {
        'config': 'engineering/diagrams.json',
    },
    'layout': {},
    'feature-slices': {},
    'profile': {},
}


def _merge(base: Any, override: Any) -> Any:
    if isinstance(base, dict) and isinstance(override, dict):
        merged = dict(base)
        for key, value in override.items():
            merged[key] = _merge(base.get(key), value) if key in base else value
        return merged
    return override


def load_config(path: str | Path | None = None) -> dict[str, Any]:
    config = json.loads(json.dumps(DEFAULT_CONFIG))
    if path is not None:
        resolved = Path(path).resolve()
        override = json.loads(resolved.read_text(encoding='utf-8'))
        if not isinstance(override, dict):
            raise ValueError('rules config must be a JSON object')
        if override.get('format') not in (None, 'engineering-rules/v1'):
            raise ValueError(f"unsupported rules config format: {override.get('format')}")
        config = _merge(config, override)
        config['_config_root'] = str(resolved.parent)
    return config
