from __future__ import annotations

import json
from pathlib import Path
import tempfile
import unittest

from c4_manifest import DiagramError, load_manifest, validate_puml
from c4_plantuml import validate_svg
from diagrams import build_plan, compare_outputs, extra_outputs, remove_extra_outputs, write_outputs

SVG = b'<svg xmlns="http://www.w3.org/2000/svg" width="120px" height="60px"></svg>'


def fake_renderer(kind: str, text: str) -> bytes:
    if 'SHOW_INDEX' in text:
        return SVG.replace(b'60px', b'90px')
    return SVG


def alternate_platform_renderer(kind: str, text: str) -> bytes:
    return fake_renderer(kind, text).replace(b'width="120px"', b'width="132px"')


def puml(body: str) -> str:
    return f'@startuml\n{body}\n@enduml\n'


def write_sources(root: Path) -> None:
    sources = {
        'rules-landscape.puml': puml(
            'Person(user, "User")\nSystem(sys, "System")\nRel(user, sys, "Uses")'
        ),
        'rules-context.puml': puml('Person(user, "User")\nSystem_Ext(sys, "System")'),
        'rules-container.puml': puml('Container(app, "App", "Python")'),
        'rules-component.puml': puml('Component(part, "Part", "Python")'),
        'rules-sequence.puml': puml(
            'SHOW_INDEX()\nPerson(user, "User")\nContainer(app, "App", "Python")\nRel(user, app, "Runs")'
        ),
    }
    source_dir = root / 'docs' / 'diagrams' / 'sources'
    source_dir.mkdir(parents=True)
    for name, text in sources.items():
        (source_dir / name).write_text(text, encoding='utf-8')


def manifest() -> dict:
    return {
        'format': 'c4-diagrams/v1',
        'title': 'Test Diagrams',
        'description': 'Deterministic test manifest.',
        'source_dir': 'docs/diagrams/sources',
        'output_dir': 'docs/diagrams/generated',
        'explorer': 'docs/diagrams/test-explorer.html',
        'landscape': 'rules-landscape',
        'systems': [
            {
                'id': 'rules',
                'name': 'Rules',
                'context': 'rules-context',
                'container': 'rules-container',
                'sequences': [{'id': 'run', 'name': 'Run', 'diagram': 'rules-sequence'}],
                'containers': [
                    {
                        'id': 'engine',
                        'name': 'Engine',
                        'components': [{'id': 'component', 'name': 'Component', 'diagram': 'rules-component'}],
                    }
                ],
            }
        ],
    }


def write_repo(root: Path) -> str:
    (root / 'engineering').mkdir(parents=True)
    write_sources(root)
    config_path = 'engineering/diagrams.json'
    (root / config_path).write_text(json.dumps(manifest()), encoding='utf-8')
    return config_path


class DiagramPlanTests(unittest.TestCase):
    def test_build_plan_generates_all_views_and_explorer(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            config_path = write_repo(root)
            loaded, outputs = build_plan(root, config_path, renderer=fake_renderer)
            self.assertEqual(len(loaded['diagrams']), 5)
            self.assertIn('docs/diagrams/generated/rules-landscape.svg', outputs)
            self.assertIn('docs/diagrams/generated/rules-sequence.svg', outputs)
            self.assertIn('docs/diagrams/test-explorer.html', outputs)
            explorer = outputs['docs/diagrams/test-explorer.html'].decode('utf-8')
            self.assertIn('Source digest: sha256:', explorer)
            self.assertNotIn('__TITLE__', explorer)

    def test_write_compare_and_remove_extra_outputs(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            config_path = write_repo(root)
            loaded, outputs = build_plan(root, config_path, renderer=fake_renderer)
            write_outputs(root, outputs)
            self.assertEqual(compare_outputs(root, loaded, outputs), [])
            extra = root / 'docs' / 'diagrams' / 'generated' / 'old.svg'
            extra.write_bytes(b'old')
            self.assertEqual(extra_outputs(root, loaded, outputs), ['docs/diagrams/generated/old.svg'])
            remove_extra_outputs(root, ['docs/diagrams/generated/old.svg'])
            self.assertFalse(extra.exists())

    def test_compare_reports_missing_and_stale_outputs(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            config_path = write_repo(root)
            loaded, outputs = build_plan(root, config_path, renderer=fake_renderer)
            write_outputs(root, outputs)
            target = root / 'docs' / 'diagrams' / 'generated' / 'rules-container.svg'
            target.write_bytes(b'stale')
            findings = compare_outputs(root, loaded, outputs)
            self.assertIn('DIAGRAM-STALE docs/diagrams/generated/rules-container.svg', findings)
            target.unlink()
            findings = compare_outputs(root, loaded, outputs)
            self.assertIn('DIAGRAM-MISSING docs/diagrams/generated/rules-container.svg', findings)

    def test_duplicate_diagram_id_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            config_path = write_repo(root)
            path = root / config_path
            data = json.loads(path.read_text(encoding='utf-8'))
            data['systems'][0]['deployment'] = 'rules-landscape'
            path.write_text(json.dumps(data), encoding='utf-8')
            with self.assertRaisesRegex(DiagramError, 'duplicate diagram id'):
                load_manifest(root, config_path)

    def test_remote_include_is_rejected(self) -> None:
        source = '@startuml\nPerson(u, "U")\nSystem(s, "S")\n!include https://example.test/a.puml\n@enduml\n'
        with self.assertRaisesRegex(DiagramError, 'disallowed include'):
            validate_puml('context', source, 'test.puml')

    def test_absolute_source_path_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            config_path = write_repo(root)
            path = root / config_path
            data = json.loads(path.read_text(encoding='utf-8'))
            data['source_dir'] = '/tmp/sources'
            path.write_text(json.dumps(data), encoding='utf-8')
            with self.assertRaisesRegex(DiagramError, 'repository-relative'):
                load_manifest(root, config_path)

    def test_platform_specific_geometry_keeps_provenance_current(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            config_path = write_repo(root)
            first_manifest, first_outputs = build_plan(root, config_path, renderer=fake_renderer)
            write_outputs(root, first_outputs)
            _, second_outputs = build_plan(root, config_path, renderer=alternate_platform_renderer)
            self.assertEqual(compare_outputs(root, first_manifest, second_outputs), [])
            self.assertEqual(write_outputs(root, second_outputs), [])

    def test_svg_tampering_is_reported_as_stale(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            config_path = write_repo(root)
            loaded, outputs = build_plan(root, config_path, renderer=fake_renderer)
            write_outputs(root, outputs)
            target = root / 'docs' / 'diagrams' / 'generated' / 'rules-container.svg'
            data = target.read_bytes()
            target.write_bytes(data.replace(b'width="120px"', b'width="121px"', 1))
            findings = compare_outputs(root, loaded, outputs)
            self.assertIn('DIAGRAM-STALE docs/diagrams/generated/rules-container.svg', findings)

    def test_invalid_svg_is_rejected(self) -> None:
        with self.assertRaisesRegex(DiagramError, 'invalid SVG'):
            validate_svg(b'<svg', 'broken')


if __name__ == '__main__':
    unittest.main()
