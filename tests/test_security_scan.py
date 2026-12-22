import tempfile
import unittest
from pathlib import Path

from security_scan import check_security_baseline, check_secrets, check_workflows


class SecurityBaselineTests(unittest.TestCase):
    def setUp(self):
        workspace = tempfile.TemporaryDirectory()
        self.addCleanup(workspace.cleanup)
        self.root = Path(workspace.name).resolve()
        workflow = self.root / '.github' / 'workflows'
        workflow.mkdir(parents=True)
        (workflow / 'verify.yml').write_text(
            'name: verify\non: pull_request\npermissions:\n  contents: read\njobs:\n  verify:\n    steps:\n'
            '      - uses: actions/checkout@' + 'a' * 40 + '\n'
            '        with:\n          persist-credentials: false\n',
            encoding='utf-8',
        )

    def test_repository_baseline_passes_and_flags_known_bad_patterns(self):
        self.assertEqual(check_security_baseline(self.root), [])
        token = 'ghp_' + 'A' * 36
        (self.root / 'leak.txt').write_text(f'first\n{token}\n', encoding='utf-8')
        key_header = '-----BEGIN ' + 'PRIVATE KEY-----'
        (self.root / 'sample.txt').write_text(key_header + '\n', encoding='utf-8')
        self.assertEqual(check_secrets(self.root), [
            'SECRET-GITHUB-TOKEN leak.txt:2',
            'SECRET-PRIVATE-KEY sample.txt:1',
        ])

    def test_secret_filenames_are_rejected_without_flagging_examples(self):
        (self.root / '.env').write_text('placeholder\n', encoding='utf-8')
        (self.root / '.env.example').write_text('placeholder\n', encoding='utf-8')
        (self.root / 'service.key').write_text('placeholder\n', encoding='utf-8')
        self.assertEqual(check_secrets(self.root), [
            'SECRET-FILE .env',
            'SECRET-FILE service.key',
        ])

    def test_workflow_checks_reject_unpinned_actions_and_write_permissions(self):
        workflow = self.root / '.github' / 'workflows' / 'verify.yml'
        workflow.write_text(
            'name: verify\non: [pull_request_target]\npermissions:\n  contents: write\njobs:\n  verify:\n    steps:\n'
            '      - uses: actions/checkout@v6\n'
            '        with:\n          persist-credentials: true\n',
            encoding='utf-8',
        )
        self.assertEqual(check_workflows(self.root), [
            'WORKFLOW-CREDENTIALS .github/workflows/verify.yml:10',
            'WORKFLOW-PERMISSIONS .github/workflows/verify.yml: expected read-only permissions',
            'WORKFLOW-PIN .github/workflows/verify.yml:8',
            'WORKFLOW-TRIGGER .github/workflows/verify.yml:2',
        ])

    def test_missing_workflow_and_unreadable_utf8_fail_closed(self):
        for path in (self.root / '.github' / 'workflows').iterdir():
            path.unlink()
        self.assertEqual(check_workflows(self.root), ['WORKFLOW-MISSING .github/workflows/*.yml'])
        (self.root / '.github' / 'workflows' / 'verify.yml').write_bytes(b'\xff\xfe')
        self.assertTrue(any(item.startswith('WORKFLOW-READ ') for item in check_workflows(self.root)))

    def test_repository_itself_passes_the_baseline(self):
        repository = Path(__file__).resolve().parents[1]
        self.assertEqual(check_security_baseline(repository), [])
