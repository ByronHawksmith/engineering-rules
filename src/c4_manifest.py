"""Load and validate deterministic C4 diagram manifests and PlantUML sources."""

from __future__ import annotations

import json
from pathlib import Path
import re
from typing import Any

ID_PATTERN = re.compile(r'^[a-z0-9][a-z0-9._-]{0,63}$')
INCLUDE_PATTERN = re.compile(r'^\s*!(?:include|include_once|includeurl|import)\b')
DYNAMIC_INCLUDE = '!include_once RELATIVE_INCLUDE/C4_Dynamic.puml'
REQUIRED_MARKERS = {
    'landscape': (r'\b(?:Person|Person_Ext)\s*\(', r'\b(?:System|System_Ext)\s*\('),
    'context': (r'\b(?:Person|Person_Ext)\s*\(', r'\b(?:System|System_Ext)\s*\('),
    'container': (r'\bContainer(?:_Ext|Db|Queue)?\s*\(',),
    'component': (r'\bComponent(?:_Ext|Db|Queue)?\s*\(',),
    'deployment': (r'\b(?:Deployment_Node|Node)(?:_[LR])?\s*\(',),
    'sequence': (r'\bRel\s*\(',),
    'dynamic': (r'\bRelIndex\s*\(',),
}
KIND_ORDER = ('landscape', 'context', 'container', 'component', 'deployment', 'sequence', 'dynamic')


class DiagramError(ValueError):
    """Invalid diagram configuration or source."""


def relative_path(value: Any, label: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise DiagramError(f'{label} must be a non-empty string')
    text = value.strip()
    parts = text.split('/')
    if text.startswith('/') or '\\' in text or any(part in ('', '.', '..') for part in parts):
        raise DiagramError(f'{label} must be a repository-relative path: {text}')
    return text


def diagram_id(value: Any, label: str, seen: set[str]) -> str:
    if not isinstance(value, str) or not ID_PATTERN.fullmatch(value):
        raise DiagramError(f'{label} must be a stable lowercase id')
    if value in seen:
        raise DiagramError(f'duplicate diagram id: {value}')
    seen.add(value)
    return value


def text_field(obj: dict[str, Any], key: str, context: str) -> str:
    value = obj.get(key)
    if not isinstance(value, str) or not value.strip():
        raise DiagramError(f'{context}.{key} must be a non-empty string')
    return value.strip()


def optional_text(obj: dict[str, Any], key: str, context: str) -> str | None:
    value = obj.get(key)
    if value is None:
        return None
    return text_field(obj, key, context)


def list_field(obj: dict[str, Any], key: str, context: str) -> list[Any]:
    value = obj.get(key, [])
    if value is None:
        return []
    if not isinstance(value, list):
        raise DiagramError(f'{context}.{key} must be an array')
    return value


def diagram_ref(value: Any, seen: set[str], context: str) -> str:
    return diagram_id(value, context, seen)


def manifest_entry(manifest: dict[str, Any], raw: Any, label: str) -> dict[str, Any]:
    if not isinstance(raw, dict):
        raise DiagramError(f'{label} must be an object')
    seen: set[str] = set()
    source_dir = relative_path(manifest.get('source_dir', 'docs/diagrams/sources'), 'source_dir')
    output_dir = relative_path(manifest.get('output_dir', 'docs/diagrams/generated'), 'output_dir')
    title = text_field(manifest, 'title', 'manifest')
    description = text_field(manifest, 'description', 'manifest')
    explorer = relative_path(manifest.get('explorer'), 'explorer')
    systems_raw = manifest.get('systems')
    if not isinstance(systems_raw, list) or not systems_raw:
        raise DiagramError('systems must be a non-empty array')
    system_ids: set[str] = set()
    systems = [system_entry(item, index, seen, system_ids) for index, item in enumerate(systems_raw)]
    landscape = None
    if manifest.get('landscape') is not None:
        landscape = diagram_ref(manifest['landscape'], seen, 'landscape')
    diagrams = build_diagrams(landscape, systems, source_dir, output_dir)
    return {
        'title': title,
        'description': description,
        'source_dir': source_dir,
        'output_dir': output_dir,
        'explorer': explorer,
        'landscape': landscape,
        'systems': systems,
        'diagrams': diagrams,
    }


def system_entry(raw: Any, index: int, seen: set[str], system_ids: set[str]) -> dict[str, Any]:
    context = f'systems[{index}]'
    if not isinstance(raw, dict):
        raise DiagramError(f'{context} must be an object')
    system_id = diagram_id(raw.get('id'), f'{context}.id', system_ids)
    name = text_field(raw, 'name', context)
    context_ref = diagram_ref(raw.get('context'), seen, f'{context}.context')
    container_ref = diagram_ref(raw.get('container'), seen, f'{context}.container')
    deployment = optional_text(raw, 'deployment', context)
    if deployment is not None:
        deployment = diagram_ref(deployment, seen, f'{context}.deployment')
    sequences = sequence_entries(raw, context, seen)
    containers = container_entries(raw, context, seen)
    return {
        'id': system_id,
        'name': name,
        'context': context_ref,
        'container': container_ref,
        'deployment': deployment,
        'sequences': sequences,
        'containers': containers,
    }


def sequence_entries(raw: dict[str, Any], context: str, seen: set[str]) -> list[dict[str, str]]:
    entries: list[dict[str, str]] = []
    ids: set[str] = set()
    for index, item in enumerate(list_field(raw, 'sequences', context)):
        label = f'{context}.sequences[{index}]'
        if not isinstance(item, dict):
            raise DiagramError(f'{label} must be an object')
        entries.append({
            'id': diagram_id(item.get('id'), f'{label}.id', ids),
            'name': text_field(item, 'name', label),
            'diagram': diagram_ref(item.get('diagram'), seen, f'{label}.diagram'),
        })
    return entries


def component_entries(raw: dict[str, Any], context: str, seen: set[str]) -> list[dict[str, str]]:
    entries: list[dict[str, str]] = []
    ids: set[str] = set()
    for index, item in enumerate(list_field(raw, 'components', context)):
        label = f'{context}.components[{index}]'
        if not isinstance(item, dict):
            raise DiagramError(f'{label} must be an object')
        entries.append({
            'id': diagram_id(item.get('id'), f'{label}.id', ids),
            'name': text_field(item, 'name', label),
            'diagram': diagram_ref(item.get('diagram'), seen, f'{label}.diagram'),
        })
    return entries


def container_entries(raw: dict[str, Any], context: str, seen: set[str]) -> list[dict[str, Any]]:
    entries: list[dict[str, Any]] = []
    ids: set[str] = set()
    for index, item in enumerate(list_field(raw, 'containers', context)):
        label = f'{context}.containers[{index}]'
        if not isinstance(item, dict):
            raise DiagramError(f'{label} must be an object')
        entries.append({
            'id': diagram_id(item.get('id'), f'{label}.id', ids),
            'name': text_field(item, 'name', label),
            'components': component_entries(item, label, seen),
        })
    return entries


def build_diagrams(
    landscape: str | None,
    systems: list[dict[str, Any]],
    source_dir: str,
    output_dir: str,
) -> list[dict[str, str]]:
    diagrams: list[dict[str, str]] = []

    def add(kind: str, name: str) -> None:
        diagrams.append({
            'id': name,
            'kind': kind,
            'source': f'{source_dir}/{name}.puml',
            'output': f'{output_dir}/{name}.svg',
        })

    if landscape:
        add('landscape', landscape)
    for system in systems:
        add('context', system['context'])
        add('container', system['container'])
        if system['deployment']:
            add('deployment', system['deployment'])
        for sequence in system['sequences']:
            add('sequence', sequence['diagram'])
        for container in system['containers']:
            for component in container['components']:
                add('component', component['diagram'])
    return diagrams


def load_manifest(root: Path, config_path: str) -> dict[str, Any]:
    path = root / relative_path(config_path, 'diagrams config')
    try:
        raw = json.loads(path.read_text(encoding='utf-8'))
    except OSError as error:
        raise DiagramError(f'cannot read {config_path}: {error}') from error
    except ValueError as error:
        raise DiagramError(f'invalid JSON in {config_path}: {error}') from error
    if not isinstance(raw, dict) or raw.get('format') != 'c4-diagrams/v1':
        raise DiagramError(f'{config_path} must use format c4-diagrams/v1')
    return manifest_entry(raw, raw, config_path)


def validate_puml(kind: str, text: str, source: str) -> None:
    if kind not in KIND_ORDER:
        raise DiagramError(f'unsupported diagram kind: {kind}')
    lines = [line.strip() for line in text.splitlines()]
    if not any(line.startswith('@startuml') for line in lines) or not any(line == '@enduml' for line in lines):
        raise DiagramError(f'{source} must be bounded by @startuml and @enduml')
    for line in lines:
        if INCLUDE_PATTERN.match(line) and line != DYNAMIC_INCLUDE:
            raise DiagramError(f'{source} contains a disallowed include: {line}')
        if '://' in line and INCLUDE_PATTERN.match(line):
            raise DiagramError(f'{source} cannot include remote content')
    for marker in REQUIRED_MARKERS[kind]:
        if not re.search(marker, text):
            raise DiagramError(f'{source} does not look like a {kind} C4 diagram')
    if kind == 'dynamic' and DYNAMIC_INCLUDE not in lines:
        raise DiagramError(f'{source} must include C4_Dynamic.puml')


def read_sources(root: Path, manifest: dict[str, Any]) -> dict[str, str]:
    sources: dict[str, str] = {}
    for diagram in manifest['diagrams']:
        path = root / diagram['source']
        try:
            text = path.read_text(encoding='utf-8')
        except OSError as error:
            raise DiagramError(f'cannot read diagram source {diagram["source"]}: {error}') from error
        validate_puml(diagram['kind'], text, diagram['source'])
        sources[diagram['source']] = text
    return sources
