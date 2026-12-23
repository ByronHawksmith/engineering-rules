import tempfile
import unittest
from pathlib import Path

from test_files import write_fixture

from architecture_policy import check_architecture
from config import load_config
from import_graph import ts_imports


class ArchitecturePolicyTests(unittest.TestCase):
    def setUp(self):
        workspace = tempfile.TemporaryDirectory()
        self.addCleanup(workspace.cleanup)
        self.root = Path(workspace.name).resolve()

    def test_accepts_minimal_clean_fixture(self):
        self.assertEqual(check_architecture(self.root), [])

    def test_accepts_configurable_role_prefixes(self):
        write_fixture(self.root, 'domain/rule.ts', "import { other } from './other.ts';\nexport const rule = other;\n")
        write_fixture(self.root, 'domain/other.ts', 'export const other = 1;\n')
        config = load_config()
        config['architecture']['roots'] = ['domain']
        config['architecture']['role_prefixes'] = [['domain/', 'pure']]
        config['architecture']['role_edges'] = {'pure': ['pure']}
        self.assertEqual(check_architecture(self.root, config), [])
        write_fixture(
            self.root,
            'domain/bad.ts',
            "import { readFileSync } from 'node:fs';\nexport const x = readFileSync;\n",
        )
        findings = check_architecture(self.root, config)
        self.assertIn('RULE-IMPORT-EXTERNAL domain/bad.ts:1: node:fs (pure)', findings)

    def test_rejects_forbidden_core_and_cross_slice_imports(self):
        write_fixture(
            self.root,
            'packages/engineering/core.ts',
            "import { readFileSync } from 'node:fs';\nexport const count = readFileSync;\n",
        )
        write_fixture(
            self.root,
            'apps/one/worker.ts',
            "import { helper } from '../two/helper.ts';\nexport const value = helper;\n",
        )
        write_fixture(self.root, 'apps/two/helper.ts', 'export const helper = 1;\n')
        findings = check_architecture(self.root)
        self.assertIn('RULE-IMPORT-EXTERNAL packages/engineering/core.ts:1: node:fs (pure)', findings)
        self.assertIn('RULE-SLICE-IMPORT apps/one/worker.ts:1: apps/one/worker.ts -> apps/two/helper.ts', findings)

    def test_reports_import_cycles(self):
        write_fixture(self.root, 'apps/one/a.ts', "import { b } from './b.ts';\nexport const a = b + 1;\n")
        write_fixture(self.root, 'apps/one/b.ts', "import { a } from './a.ts';\nexport const b = a + 1;\n")
        findings = check_architecture(self.root)
        cycles = [item for item in findings if item.startswith('RULE-IMPORT-CYCLE')]
        self.assertEqual(len(cycles), 1)
        self.assertIn('apps/one/a.ts', cycles[0])
        self.assertIn('apps/one/b.ts', cycles[0])

    def test_rejects_adapter_file_outside_slice(self):
        write_fixture(self.root, 'apps/flat.ts', 'export const flat = 1;\n')
        findings = check_architecture(self.root)
        self.assertIn('RULE-ADAPTER-PATH apps/flat.ts', findings)

    def test_rejects_unresolved_relative_import(self):
        write_fixture(
            self.root,
            'apps/one/worker.ts',
            "import { missing } from './missing.ts';\nexport const value = missing;\n",
        )
        findings = check_architecture(self.root)
        self.assertIn('RULE-IMPORT-UNRESOLVED apps/one/worker.ts:1: ./missing.ts', findings)

    def test_allows_missing_experiment_scratch_raw_asset_only(self):
        write_fixture(
            self.root,
            'experiments/m0/probe.ts',
            "import graph from './scratch.fabro?raw';\nexport const text = graph;\n",
        )
        self.assertEqual(check_architecture(self.root), [])
        write_fixture(
            self.root,
            'packages/engineering/probe.ts',
            "import graph from './scratch.fabro?raw';\nexport const text = graph;\n",
        )
        findings = check_architecture(self.root)
        self.assertIn(
            'RULE-IMPORT-UNRESOLVED packages/engineering/probe.ts:1: ./scratch.fabro?raw',
            findings,
        )

    def test_extracts_imports_without_template_or_comment_false_positives(self):
        source = (
            "// import fake from './comment.ts';\n"
            "import type { Shape } from './shape.ts';\n"
            "const text = `import other from './template.ts'`;\n"
            "import { actual } from './actual.ts';\n"
        )
        records = ts_imports(source)
        self.assertEqual([item['specifier'] for item in records], ['./shape.ts', './actual.ts'])
        self.assertEqual([item['type_only'] for item in records], [True, False])


if __name__ == '__main__':
    unittest.main()
