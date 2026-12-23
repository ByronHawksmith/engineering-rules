"""Plan, compare, and write deterministic C4 diagram outputs."""

from __future__ import annotations

from pathlib import Path
import subprocess
import tempfile
from typing import Any, Callable

from c4_explorer import build_model, render_explorer, source_digest
from c4_manifest import DiagramError, load_manifest, read_sources
from c4_outputs import attach_metadata, includes_digest, is_current, metadata_for
from c4_plantuml import (
    ASSETS_DIR,
    PLANTUML_VERSION,
    install_plantuml,
    prepare_includes,
    render_diagram,
    validate_svg,
)

Renderer = Callable[[str, str], bytes]


def _real_renderer(root: Path, includes_dir: Path, work_dir: Path) -> Renderer:
    binary = install_plantuml(root)
    work_dir.mkdir(parents=True, exist_ok=True)

    def render(kind: str, text: str) -> bytes:
        return render_diagram(binary, includes_dir, kind, text, work_dir)

    return render


def _check_collisions(manifest: dict[str, Any], outputs: dict[str, bytes]) -> None:
    if manifest['explorer'] in outputs:
        raise DiagramError(f'explorer path collides with a diagram output: {manifest["explorer"]}')
    source_paths = {diagram['source'] for diagram in manifest['diagrams']}
    collisions = sorted(source_paths.intersection(outputs))
    if collisions:
        raise DiagramError(f'diagram output collides with source: {collisions[0]}')


def build_plan(
    root: Path,
    config_path: str,
    renderer: Renderer | None = None,
    assets_dir: Path = ASSETS_DIR,
) -> tuple[dict[str, Any], dict[str, bytes]]:
    manifest = load_manifest(root, config_path)
    sources = read_sources(root, manifest)
    outputs: dict[str, bytes] = {}
    includes_hash = includes_digest(assets_dir)
    renderer_name = f'plantuml-{PLANTUML_VERSION}'
    with tempfile.TemporaryDirectory(prefix='dkf-c4-render-') as temporary:
        temp = Path(temporary)
        includes = prepare_includes(assets_dir, temp / 'C4')
        chosen = renderer or _real_renderer(root, includes, temp / 'work')
        for diagram in manifest['diagrams']:
            text = sources[diagram['source']]
            svg = chosen(diagram['kind'], text)
            validate_svg(svg, diagram['id'])
            metadata = metadata_for(diagram, text, includes_hash, renderer_name)
            outputs[diagram['output']] = attach_metadata(svg, metadata)
    _check_collisions(manifest, outputs)
    model = build_model(manifest, root)
    digest = source_digest(root, config_path, manifest)
    template = assets_dir / 'explorer-template.html'
    outputs[manifest['explorer']] = render_explorer(manifest, model, digest, template)
    return manifest, outputs


def compare_outputs(root: Path, manifest: dict[str, Any], outputs: dict[str, bytes]) -> list[str]:
    findings: list[str] = []
    for relative, expected in sorted(outputs.items()):
        path = root / relative
        if not path.is_file():
            findings.append(f'DIAGRAM-MISSING {relative}')
        elif not _output_matches(relative, path.read_bytes(), expected):
            findings.append(f'DIAGRAM-STALE {relative}')
    for relative in extra_outputs(root, manifest, outputs):
        findings.append(f'DIAGRAM-UNREFERENCED {relative}')
    return findings


def extra_outputs(root: Path, manifest: dict[str, Any], outputs: dict[str, bytes]) -> list[str]:
    output_dir = root / manifest['output_dir']
    if not output_dir.is_dir():
        return []
    expected = {key for key in outputs if key.endswith('.svg')}
    extras = []
    for path in sorted(output_dir.glob('*.svg')):
        relative = path.relative_to(root).as_posix()
        if relative not in expected:
            extras.append(relative)
    return extras


def _output_matches(relative: str, existing: bytes, expected: bytes) -> bool:
    if relative.endswith('.svg'):
        return is_current(existing, expected)
    return existing == expected


def write_outputs(root: Path, outputs: dict[str, bytes]) -> list[str]:
    changed = []
    for relative, payload in sorted(outputs.items()):
        path = root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        current = path.read_bytes() if path.is_file() else None
        if current is None or not _output_matches(relative, current, payload):
            path.write_bytes(payload)
            changed.append(relative)
    return changed


def remove_extra_outputs(root: Path, extras: list[str]) -> None:
    for relative in extras:
        (root / relative).unlink()


def _stage(root: Path, paths: list[str]) -> None:
    if not paths:
        return
    result = subprocess.run(
        ['git', 'add', '-A', '--', *paths],
        cwd=root,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        check=False,
    )
    if result.returncode != 0:
        raise DiagramError(f'git add failed: {result.stderr.strip()}')


def check_diagrams(root: Path, config: dict[str, Any]) -> list[str]:
    settings = config.get('diagrams') or {}
    config_path = settings.get('config', 'engineering/diagrams.json')
    if not isinstance(config_path, str) or not config_path.strip():
        return ['DIAGRAM-CONFIG diagrams.config must be a non-empty relative path']
    try:
        manifest, outputs = build_plan(root, config_path.strip())
    except (DiagramError, OSError, subprocess.SubprocessError) as error:
        return [f'DIAGRAM-ERROR {error}']
    return compare_outputs(root, manifest, outputs)
