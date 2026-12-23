"""Build deterministic explorer metadata and HTML for a C4 diagram manifest."""

from __future__ import annotations

import hashlib
import html
import json
import os
from pathlib import Path
from typing import Any

from c4_plantuml import PLANTUML_VERSION


def relative_image(root: Path, explorer: str, output: str) -> str:
    explorer_dir = (root / explorer).parent
    return Path(os.path.relpath(root / output, explorer_dir)).as_posix()


def make_view(view_id: str, label: str, image: str, breadcrumbs: list[str]) -> dict[str, Any]:
    return {'id': view_id, 'label': label, 'image': image, 'breadcrumbs': breadcrumbs}


def system_views(system: dict[str, Any], manifest: dict[str, Any], root: Path) -> list[dict[str, Any]]:
    explorer = manifest['explorer']
    name = system['name']
    views = [
        view(system, manifest, root, 'context', 'Context', system['context'], [name, 'Context']),
        view(system, manifest, root, 'container', 'Container', system['container'], [name, 'Container']),
    ]
    if system['deployment']:
        views.append(view(
            system, manifest, root, 'deployment', 'Deployment', system['deployment'], [name, 'Deployment']
        ))
    for sequence in system['sequences']:
        views.append(view(
            system,
            manifest,
            root,
            f'sequence__{sequence["id"]}',
            f'Sequence: {sequence["name"]}',
            sequence['diagram'],
            [name, 'Sequences', sequence['name']],
        ))
    return views


def view(
    system: dict[str, Any],
    manifest: dict[str, Any],
    root: Path,
    suffix: str,
    label: str,
    diagram_id: str,
    breadcrumbs: list[str],
) -> dict[str, Any]:
    return make_view(
        f'{system["id"]}__{suffix}',
        label,
        image_for(manifest, root, manifest['explorer'], diagram_id),
        breadcrumbs,
    )


def container_views(system: dict[str, Any], manifest: dict[str, Any], root: Path) -> list[dict[str, Any]]:
    explorer = manifest['explorer']
    name = system['name']
    views = []
    for container in system['containers']:
        components = [
            make_view(
                f'{system["id"]}__container__{container["id"]}__component__{component["id"]}',
                component['name'],
                image_for(manifest, root, explorer, component['diagram']),
                [name, container['name'], component['name']],
            )
            for component in container['components']
        ]
        views.append({'id': container['id'], 'name': container['name'], 'components': components})
    return views


def image_for(manifest: dict[str, Any], root: Path, explorer: str, diagram_id: str) -> str:
    output = next(item['output'] for item in manifest['diagrams'] if item['id'] == diagram_id)
    return relative_image(root, explorer, output)


def build_model(manifest: dict[str, Any], root: Path) -> dict[str, Any]:
    landscape = None
    if manifest['landscape']:
        landscape = make_view(
            'landscape',
            'Landscape',
            image_for(manifest, root, manifest['explorer'], manifest['landscape']),
            ['Landscape'],
        )
    systems = []
    for system in manifest['systems']:
        systems.append({
            'id': system['id'],
            'name': system['name'],
            'system_views': system_views(system, manifest, root),
            'containers': container_views(system, manifest, root),
        })
    model: dict[str, Any] = {
        'schemaVersion': 1,
        'title': manifest['title'],
        'compact': False,
        'landscape': landscape,
        'systems': systems,
    }
    views = flatten_views(model)
    model['defaultViewId'] = landscape['id'] if landscape else views[0]['id']
    model['compact'] = should_compact(model)
    return model


def flatten_views(model: dict[str, Any]) -> list[dict[str, Any]]:
    ordered = [model['landscape']] if model.get('landscape') else []
    for system in model['systems']:
        ordered.extend(system['system_views'])
        for container in system['containers']:
            ordered.extend(container['components'])
    return ordered


def should_compact(model: dict[str, Any]) -> bool:
    component_count = sum(
        len(container['components'])
        for system in model['systems']
        for container in system['containers']
    )
    top_count = (1 if model.get('landscape') else 0) + sum(len(system['system_views']) for system in model['systems'])
    return len(model['systems']) == 1 and component_count <= 1 and top_count <= 5


def source_digest(root: Path, config_path: str, manifest: dict[str, Any]) -> str:
    digest = hashlib.sha256()
    pairs = [('plantuml-version', f'c4-plantuml/{PLANTUML_VERSION}'.encode())]
    config = root / config_path
    pairs.append((config_path, config.read_bytes()))
    for diagram in manifest['diagrams']:
        pairs.append((diagram['source'], (root / diagram['source']).read_bytes()))
    for name, data in sorted(pairs):
        digest.update(name.encode('utf-8') + b'\0' + len(data).to_bytes(8, 'big') + data)
    return digest.hexdigest()


def provenance_text(digest: str) -> str:
    return (
        f'Generated deterministically by Engineering Rules C4 tooling (C4-PlantUML, PlantUML {PLANTUML_VERSION}). '
        f'Source digest: sha256:{digest}. No timestamps or commit hashes are embedded. '
        'Validate the diagrams with a software architect familiar with this project.'
    )


def json_for_html(data: object) -> str:
    raw = json.dumps(data, indent=2, ensure_ascii=False)
    return raw.replace('<', '\\u003c').replace('&', '\\u0026')


def render_explorer(manifest: dict[str, Any], model: dict[str, Any], digest: str, template_path: Path) -> bytes:
    template = template_path.read_text(encoding='utf-8')
    replacements = {
        '__TITLE__': html.escape(manifest['title'], quote=True),
        '__SYSTEM_DESCRIPTION__': html.escape(manifest['description'], quote=True),
        '__PROVENANCE__': html.escape(provenance_text(digest), quote=True),
        '__EXPLORER_MODEL_JSON__': json_for_html(model),
    }
    output = template
    for placeholder, value in replacements.items():
        if placeholder not in output:
            raise ValueError(f'explorer template is missing {placeholder}')
        output = output.replace(placeholder, value)
    return output.encode('utf-8')
