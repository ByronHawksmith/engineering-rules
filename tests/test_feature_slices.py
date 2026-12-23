import tempfile
import unittest
from pathlib import Path

from test_files import write_fixture

from feature_slices import check_feature_slices


class FeatureSliceTests(unittest.TestCase):
    def setUp(self):
        workspace = tempfile.TemporaryDirectory()
        self.addCleanup(workspace.cleanup)
        self.root = Path(workspace.name).resolve()
        self.config = {
            'feature-slices': {
                'application_root': 'src/application',
                'domain_root': 'src/domain',
                'tests_root': 'tests',
                'adapter_roots': ['src/adapters/http'],
            },
        }

    def add_command_slice(self, feature='items', use_case='create-item', files=None):
        base = f'src/application/{feature}/{use_case}'
        defaults = {
            'command.ts': 'export interface CreateItemCommand { name: string }\n',
            'handler.ts': 'export function createItem(input: unknown) {\n  return input;\n}\n',
            'validator.ts': 'export function validateCreateItem() {\n  return true;\n}\n',
        }
        for name, text in (defaults if files is None else files).items():
            write_fixture(self.root, f'{base}/{name}', text)

    def add_feature_support(self, feature='items', use_case='create-item'):
        write_fixture(self.root, f'src/domain/{feature}/entity.ts', 'export function makeItem() {\n  return {};\n}\n')
        write_fixture(self.root, f'tests/domain/{feature}/entity.test.ts', 'export const tested = true;\n')
        write_fixture(self.root, f'tests/application/{feature}/{use_case}.test.ts', 'export const tested = true;\n')
        adapter = f'src/adapters/http/{feature}/{use_case}.ts'
        write_fixture(self.root, adapter, 'export function endpoint() {\n  return 1;\n}\n')
        write_fixture(
            self.root,
            f'tests/adapters/http/{feature}/{use_case}.test.ts',
            'export const tested = true;\n',
        )

    def test_accepts_complete_command_and_query_slices(self):
        self.add_command_slice()
        self.add_feature_support()
        write_fixture(self.root, 'src/application/items/list-items/query.ts', 'export interface ListItemsQuery {}\n')
        handler = 'src/application/items/list-items/handler.ts'
        write_fixture(self.root, handler, 'export function listItems() {\n  return [];\n}\n')
        write_fixture(self.root, 'tests/application/items/list-items.test.ts', 'export const tested = true;\n')
        adapter = 'src/adapters/http/items/list-items.ts'
        write_fixture(self.root, adapter, 'export function endpoint() {\n  return [];\n}\n')
        write_fixture(self.root, 'tests/adapters/http/items/list-items.test.ts', 'export const tested = true;\n')
        self.assertEqual(check_feature_slices(self.root, self.config), [])

    def test_reports_missing_slice_parts(self):
        self.add_command_slice(files={
            'command.ts': 'export interface CreateItemCommand { name: string }\n',
            'handler.ts': 'export function createItem(input: unknown) {\n  return input;\n}\n',
        })
        findings = check_feature_slices(self.root, self.config)
        self.assertIn('FEATURE-MISSING-VALIDATOR src/application/items/create-item/validator.ts', findings)
        self.assertIn('FEATURE-MISSING-DOMAIN src/domain/items', findings)
        self.assertIn('FEATURE-MISSING-ADAPTER src/adapters/http/items/create-item.ts', findings)
        self.assertIn('FEATURE-MISSING-TEST tests/application/items/create-item.test.ts', findings)

    def test_slice_without_command_or_query_is_rejected(self):
        self.add_command_slice(files={'handler.ts': 'export function onlyHandler() {\n  return 1;\n}\n'})
        findings = check_feature_slices(self.root, self.config)
        self.assertIn('FEATURE-MISSING-COMMAND-OR-QUERY src/application/items/create-item', findings)

    def test_reports_conflict_unexpected_and_bad_names(self):
        self.add_command_slice(feature='Items', use_case='Create_Item')
        write_fixture(self.root, 'src/application/Items/Create_Item/query.ts', 'export interface BadQuery {}\n')
        write_fixture(self.root, 'src/application/Items/Create_Item/helper.ts', 'export const helper = 1;\n')
        write_fixture(self.root, 'src/application/Items/loose.ts', 'export const loose = 1;\n')
        findings = check_feature_slices(self.root, self.config)
        self.assertIn('FEATURE-CONFLICTING-COMMAND-QUERY src/application/Items/Create_Item', findings)
        self.assertIn('FEATURE-BAD-NAME src/application/Items', findings)
        self.assertIn('FEATURE-BAD-NAME src/application/Items/Create_Item', findings)
        self.assertIn(
            'FEATURE-UNEXPECTED-FILE src/application/Items/Create_Item/helper.ts',
            findings,
        )
        self.assertIn('FEATURE-UNEXPECTED-FILE src/application/Items/loose.ts', findings)

    def test_query_rejects_validator_file(self):
        self.add_command_slice(
            files={
                'query.ts': 'export interface ListQuery {}\n',
                'handler.ts': 'export function listItems() {\n  return [];\n}\n',
                'validator.ts': 'export function validateQuery() {\n  return true;\n}\n',
            },
        )
        findings = check_feature_slices(self.root, self.config)
        self.assertIn(
            'FEATURE-UNEXPECTED-FILE src/application/items/create-item/validator.ts',
            findings,
        )

    def test_missing_application_root_fails(self):
        findings = check_feature_slices(self.root, self.config)
        self.assertEqual(findings, ['FEATURE-MISSING-ROOT src/application'])

    def test_no_settings_is_noop(self):
        self.assertEqual(check_feature_slices(self.root, {}), [])


if __name__ == '__main__':
    unittest.main()
