import tempfile
import unittest
from pathlib import Path

from test_files import write_fixture

from layout import check_layout


class LayoutRuleTests(unittest.TestCase):
    def setUp(self):
        workspace = tempfile.TemporaryDirectory()
        self.addCleanup(workspace.cleanup)
        self.root = Path(workspace.name).resolve()

    def config(self, **values):
        return {'layout': values}

    def test_accepts_required_structure_and_source_roots(self):
        write_fixture(self.root, 'README.md', '# Repo\n')
        write_fixture(self.root, 'src/domain/rule.ts', 'export const rule = 1;\n')
        config = self.config(
            required=['README.md', 'src/domain'],
            forbidden=['packages'],
            source_roots=['src'],
            permitted_top_level=['README.md', 'src'],
        )
        self.assertEqual(check_layout(self.root, config), [])

    def test_reports_missing_and_forbidden_paths(self):
        write_fixture(self.root, 'packages/old.ts', 'export const old = 1;\n')
        config = self.config(required=['README.md', 'src'], forbidden=['packages'])
        findings = check_layout(self.root, config)
        self.assertIn('LAYOUT-MISSING README.md', findings)
        self.assertIn('LAYOUT-MISSING src', findings)
        self.assertIn('LAYOUT-FORBIDDEN packages', findings)

    def test_reports_source_outside_roots_and_unknown_top_level(self):
        write_fixture(self.root, 'stray/file.ts', 'export const stray = 1;\n')
        write_fixture(self.root, 'extra/note.txt', 'note\n')
        write_fixture(self.root, 'templates/output.ts', 'export const template = 1;\n')
        config = self.config(
            source_roots=['src'],
            ignored=['templates'],
            permitted_top_level=['src', 'templates'],
        )
        findings = check_layout(self.root, config)
        self.assertIn('LAYOUT-SOURCE-OUTSIDE-ROOT stray/file.ts', findings)
        self.assertIn('LAYOUT-UNKNOWN-ROOT extra', findings)
        self.assertFalse(any('templates/output.ts' in item for item in findings))

    def test_no_settings_is_noop(self):
        self.assertEqual(check_layout(self.root, {}), [])


if __name__ == '__main__':
    unittest.main()
