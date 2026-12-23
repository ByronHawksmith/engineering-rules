"""Attach and verify platform-stable provenance metadata in generated SVGs."""

from __future__ import annotations

import base64
import binascii
import hashlib
import json
from pathlib import Path
import re
from typing import Any

from c4_manifest import DiagramError

MARKER = 'dkf-c4-provenance:v1'
MARKER_PATTERN = b'<!-- ' + MARKER.encode('ascii') + b' ([A-Za-z0-9+/=]+) -->'


def includes_digest(assets_dir: Path) -> str:
    digest = hashlib.sha256()
    source_dir = assets_dir / 'includes' / 'C4'
    for path in sorted(source_dir.glob('*.puml')):
        data = path.read_bytes()
        digest.update(path.name.encode('utf-8') + b'\0' + len(data).to_bytes(8, 'big') + data)
    return digest.hexdigest()


def source_digest(text: str) -> str:
    return hashlib.sha256(text.encode('utf-8')).hexdigest()


def metadata_for(diagram: dict[str, str], text: str, includes_hash: str, renderer: str) -> dict[str, Any]:
    return {
        'format': 'dkf-c4-svg-v1',
        'diagram': diagram['id'],
        'kind': diagram['kind'],
        'source': diagram['source'],
        'sourceDigest': source_digest(text),
        'includesDigest': includes_hash,
        'renderer': renderer,
    }


def encode_metadata(metadata: dict[str, Any]) -> bytes:
    raw = json.dumps(metadata, sort_keys=True, separators=(',', ':'), ensure_ascii=True).encode('utf-8')
    return b'<!-- ' + MARKER.encode('ascii') + b' ' + base64.b64encode(raw) + b' -->'


def attach_metadata(base_svg: bytes, metadata: dict[str, Any]) -> bytes:
    base = base_svg.strip()
    if not base.endswith(b'</svg>'):
        raise DiagramError('SVG must end with </svg>')
    payload = dict(metadata)
    payload['contentDigest'] = hashlib.sha256(base).hexdigest()
    comment = encode_metadata(payload)
    return base[:-len(b'</svg>')] + comment + b'</svg>'


def split_metadata(svg: bytes) -> tuple[bytes, dict[str, Any]]:
    text = svg.strip()
    matches = list(re.finditer(MARKER_PATTERN, text))
    if len(matches) != 1:
        raise ValueError('SVG must contain exactly one C4 provenance marker')
    match = matches[0]
    raw = base64.b64decode(match.group(1), validate=True)
    metadata = json.loads(raw.decode('utf-8'))
    if not isinstance(metadata, dict) or metadata.get('format') != 'dkf-c4-svg-v1':
        raise ValueError('SVG C4 provenance metadata has an unsupported format')
    base = text[:match.start()] + text[match.end():]
    if hashlib.sha256(base).hexdigest() != metadata.get('contentDigest'):
        raise ValueError('SVG content digest does not match its provenance metadata')
    return base, metadata


def is_current(existing_svg: bytes, expected_svg: bytes) -> bool:
    try:
        _, existing = split_metadata(existing_svg)
        _, expected = split_metadata(expected_svg)
    except (ValueError, binascii.Error, UnicodeDecodeError, json.JSONDecodeError):
        return False
    keys = [key for key in expected if key != 'contentDigest']
    return all(existing.get(key) == expected[key] for key in keys)
