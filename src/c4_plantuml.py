"""Install and run pinned native PlantUML for deterministic C4 SVG rendering."""

from __future__ import annotations

import hashlib
import io
import os
from pathlib import Path
import platform
import re
import shutil
import subprocess
import sys
import tempfile
import urllib.request
import zipfile

from c4_manifest import DiagramError

PLANTUML_VERSION = '1.2026.5'
PLANTUML_ARCHIVES = {
    'macos-arm64': (
        'native-plantuml-macos-arm64-1.2026.5.zip',
        '8b978875a949a7dc123d6a2249cc037411a1221fb17b15b5ab37cb72cf428dfd',
    ),
    'linux-amd64': (
        'native-plantuml-linux-amd64-1.2026.5.zip',
        '4aacb98262cc76feb8d9ee2b16781b6a83d96dc3e7b9cbba65715f70b55c5bf4',
    ),
}
DOWNLOAD_BASE = 'https://github.com/plantuml/plantuml/releases/download/v1.2026.5/'
ARCHIVE_MEMBER = re.compile(r'^[A-Za-z0-9._-]+$')
SVG_WIDTH = re.compile(rb'\bwidth="(\d+)px"')
SVG_HEIGHT = re.compile(rb'\bheight="(\d+)px"')
ASSETS_DIR = Path(__file__).resolve().parent.parent / 'assets' / 'c4'


def platform_key() -> str:
    machine = platform.machine().lower()
    if sys.platform == 'darwin' and machine == 'arm64':
        return 'macos-arm64'
    if sys.platform.startswith('linux') and machine in ('x86_64', 'amd64'):
        return 'linux-amd64'
    raise DiagramError(f'unsupported PlantUML platform: {sys.platform}/{machine}')


def download_archive(key: str) -> bytes:
    filename, expected = PLANTUML_ARCHIVES[key]
    request = urllib.request.Request(DOWNLOAD_BASE + filename, headers={'User-Agent': 'dark-factory-diagrams'})
    with urllib.request.urlopen(request, timeout=180) as response:  # noqa: S310 - pinned HTTPS release URL
        payload = response.read()
    actual = hashlib.sha256(payload).hexdigest()
    if actual != expected:
        raise DiagramError(f'PlantUML archive digest mismatch for {filename}: {actual}')
    return payload


def extract_archive(payload: bytes, destination: Path) -> Path:
    try:
        archive = zipfile.ZipFile(io.BytesIO(payload))
    except zipfile.BadZipFile as error:
        raise DiagramError(f'invalid PlantUML archive: {error}') from error
    binary = destination / 'plantuml'
    with archive:
        for member in archive.infolist():
            if member.is_dir() or not ARCHIVE_MEMBER.fullmatch(member.filename):
                raise DiagramError(f'unsafe PlantUML archive member: {member.filename}')
            target = destination / member.filename
            target.write_bytes(archive.read(member))
            if member.filename == 'plantuml':
                target.chmod(0o755)
    if not binary.is_file():
        raise DiagramError('PlantUML archive did not contain the plantuml binary')
    return binary


def install_plantuml(root: Path) -> Path:
    key = platform_key()
    _, expected = PLANTUML_ARCHIVES[key]
    target = root / 'tooling' / '.plantuml' / PLANTUML_VERSION / key
    binary = target / 'plantuml'
    marker = target / '.archive-sha256'
    if binary.is_file() and marker.is_file() and marker.read_text(encoding='utf-8').strip() == expected:
        return binary
    payload = download_archive(key)
    temp_parent = target.parent if target.parent.exists() else None
    temporary = Path(tempfile.mkdtemp(prefix='dkf-plantuml-', dir=temp_parent))
    try:
        unpacked = temporary / 'unpacked'
        unpacked.mkdir()
        staged = extract_archive(payload, unpacked)
        if target.exists():
            shutil.rmtree(target)
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(unpacked), str(target))
        (target / '.archive-sha256').write_text(expected + '\n', encoding='utf-8')
        return target / staged.name
    finally:
        shutil.rmtree(temporary, ignore_errors=True)


def prepare_includes(assets_dir: Path, target_dir: Path) -> Path:
    source_dir = assets_dir / 'includes' / 'C4'
    if not (source_dir / 'C4_All.puml').is_file():
        raise DiagramError(f'vendored C4 includes are missing from {source_dir}')
    target_dir.mkdir(parents=True, exist_ok=True)
    for path in sorted(source_dir.glob('*.puml')):
        text = path.read_text(encoding='utf-8').replace('RELATIVE_INCLUDE', target_dir.as_posix())
        (target_dir / path.name).write_text(text, encoding='utf-8')
    return target_dir


def _render_command(binary: Path, bundle_path: Path) -> list[str]:
    return [
        str(binary),
        '-nometadata',
        '-Playout=smetana',
        '-DPLANTUML_LIMIT_SIZE=8192',
        '-charset',
        'UTF-8',
        '-I',
        str(bundle_path),
        '-tsvg',
        '-pipe',
    ]


def _run_plantuml(command: list[str], source: str, work_dir: Path) -> subprocess.CompletedProcess[bytes]:
    env = dict(os.environ, LC_ALL='C', TZ='UTC', SOURCE_DATE_EPOCH='0')
    return subprocess.run(
        command,
        input=source.encode('utf-8'),
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        cwd=work_dir,
        env=env,
        timeout=120,
        check=False,
    )


def render_diagram(
    binary: Path,
    includes_dir: Path,
    kind: str,
    source_text: str,
    work_dir: Path,
) -> bytes:
    bundle_name = 'C4_All_Sequence_Last.puml' if kind == 'sequence' else 'C4_All.puml'
    source = source_text.replace('RELATIVE_INCLUDE', includes_dir.as_posix())
    command = _render_command(binary, includes_dir / bundle_name)
    result = _run_plantuml(command, source, work_dir)
    if result.returncode != 0:
        detail = result.stderr.decode('utf-8', errors='replace').strip().splitlines()
        reason = detail[-1] if detail else f'exit {result.returncode}'
        raise DiagramError(f'PlantUML render failed for {kind}: {reason}')
    return result.stdout


def validate_svg(svg: bytes, diagram_id: str) -> None:
    text = svg.strip()
    if not text.startswith((b'<svg', b'<?xml')) or not text.endswith(b'</svg>') or b'<svg' not in text:
        raise DiagramError(f'PlantUML returned invalid SVG for {diagram_id}')
    if b'Syntax Error' in text or b'ERROR' in text:
        raise DiagramError(f'PlantUML reported an error in SVG for {diagram_id}')
    width = SVG_WIDTH.search(text)
    height = SVG_HEIGHT.search(text)
    if not width or not height or int(width.group(1)) == 0 or int(height.group(1)) == 0:
        raise DiagramError(f'PlantUML SVG has invalid dimensions for {diagram_id}')
