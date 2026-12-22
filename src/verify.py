"""Configurable document index, link, and requirement-milestone checks."""

from __future__ import annotations

from pathlib import Path
import re
from urllib.parse import unquote, urlsplit

from config import load_config

LINK = re.compile(r"(?<!!)\[[^]\n]+\]\(([^\s)]+)\)")
REQUIREMENT = re.compile(r"^\| (R\d+) \|.+\| ([^|]+) \|$", re.MULTILINE)
MILESTONE = re.compile(r"^\| (M\d+(?:\.\d+)?)\.", re.MULTILINE)


def _link_error(root: Path, path: Path, target: str) -> str | None:
    parts = urlsplit(target)
    if parts.scheme or parts.netloc or not parts.path:
        return None
    destination = (path.parent / unquote(parts.path)).resolve()
    if not destination.is_relative_to(root) or not destination.is_file():
        return f"DOC-LINK {path.relative_to(root).as_posix()}: {target}"
    return None


def _document_paths(root: Path, config: dict) -> tuple[list[Path], list[str]]:
    paths: list[Path] = []
    errors: list[str] = []
    for pattern in config['documents']['paths']:
        matches = sorted(root.glob(pattern)) if any(char in pattern for char in '*?[') else [root / pattern]
        existing = [path for path in matches if path.is_file()]
        if not existing:
            errors.append(f'DOC-MISSING {pattern}')
        for path in existing:
            if path not in paths:
                paths.append(path)
    index = root / config['documents']['index']
    if index.is_file() and index not in paths:
        paths.insert(0, index)
    return paths, errors


def _check_links(root: Path, documents: dict[Path, str], index: Path) -> list[str]:
    errors = []
    index_targets = set(LINK.findall(documents.get(index, '')))
    for path, text in documents.items():
        relative = path.relative_to(root).as_posix()
        if path != index and relative not in index_targets:
            errors.append(f'DOC-INDEX {relative}')
        for target in LINK.findall(text):
            error = _link_error(root, path, target)
            if error:
                errors.append(error)
    return errors


def _check_requirements(root: Path, documents: dict[Path, str], config: dict) -> list[str]:
    errors = []
    requirements_path = root / config['documents']['requirements']
    roadmap_path = root / config['documents']['roadmap']
    requirements = REQUIREMENT.findall(documents.get(requirements_path, ''))
    milestones = set(MILESTONE.findall(documents.get(roadmap_path, '')))
    if not requirements:
        errors.append('REQ-MISSING no requirement rows found')
    seen = set()
    for requirement, phase_list in requirements:
        if requirement in seen:
            errors.append(f'REQ-DUPLICATE {requirement}')
        seen.add(requirement)
        for phase in (item.strip() for item in phase_list.split(',')):
            if phase not in milestones:
                errors.append(f'REQ-MILESTONE {requirement}: {phase}')
    return errors


def check_documents(root: Path, config: dict | None = None) -> list[str]:
    root = Path(root).resolve()
    resolved = config or load_config()
    paths, errors = _document_paths(root, resolved)
    documents = {path: path.read_text(encoding='utf-8') for path in paths}
    index = root / resolved['documents']['index']
    errors.extend(_check_links(root, documents, index))
    errors.extend(_check_requirements(root, documents, resolved))
    return errors
