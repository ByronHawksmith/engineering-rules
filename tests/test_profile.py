import tempfile
import unittest
from pathlib import Path

from profile import check_profile


class ProfileRuleTests(unittest.TestCase):
    def setUp(self):
        workspace = tempfile.TemporaryDirectory()
        self.addCleanup(workspace.cleanup)
        self.root = Path(workspace.name).resolve()
        (self.root / 'engineering').mkdir()
        (self.root / 'engineering' / 'code-quality-baseline.tsv').write_text('\n', encoding='utf-8')
        self.config = {
            'checks': ['documents', 'layout', 'profile'],
            'commands': [{'name': 'typescript', 'command': ['node', 'tsc']}],
            'module_kinds': {'type_only': ['src/contracts/**']},
            'scan_roots': ['src', 'scripts', 'tests'],
            'code_quality': {'baseline': 'engineering/code-quality-baseline.tsv'},
            'profile': {
                'required_checks': ['documents', 'layout'],
                'required_commands': ['typescript'],
                'required_module_kinds': ['src/contracts/**'],
                'required_scan_roots': ['src'],
                'require_empty_baseline': True,
            },
        }

    def test_accepts_complete_profile_and_empty_baseline(self):
        self.assertEqual(check_profile(self.root, self.config), [])

    def test_reports_missing_required_check_command_and_settings(self):
        self.config['checks'] = ['documents']
        self.config['commands'] = []
        self.config['module_kinds']['type_only'] = []
        self.config['scan_roots'] = ['scripts']
        findings = check_profile(self.root, self.config)
        self.assertIn('PROFILE-REQUIRED-CHECK layout', findings)
        self.assertIn('PROFILE-REQUIRED-COMMAND typescript', findings)
        self.assertIn('PROFILE-MODULE-KINDS src/contracts/**', findings)
        self.assertIn('PROFILE-SCAN-ROOT src', findings)

    def test_new_repository_profile_rejects_non_empty_or_missing_baseline(self):
        baseline = self.root / 'engineering' / 'code-quality-baseline.tsv'
        baseline.write_text('CODE-FILE-LINES src/a.ts\n', encoding='utf-8')
        self.assertEqual(
            check_profile(self.root, self.config),
            ['PROFILE-BASELINE engineering/code-quality-baseline.tsv: must be empty'],
        )
        baseline.unlink()
        self.assertEqual(
            check_profile(self.root, self.config),
            ['PROFILE-BASELINE engineering/code-quality-baseline.tsv: missing'],
        )

    def test_no_profile_settings_is_noop(self):
        self.assertEqual(check_profile(self.root, {}), [])


if __name__ == '__main__':
    unittest.main()
