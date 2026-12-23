import tempfile
import unittest
from pathlib import Path

from module_kinds import check_module_kinds

ROOT = Path(__file__).resolve().parents[1]


class ModuleKindsTests(unittest.TestCase):
    def setUp(self):
        workspace = tempfile.TemporaryDirectory()
        self.addCleanup(workspace.cleanup)
        self.root = Path(workspace.name).resolve()
        (self.root / 'contracts').mkdir()
        (self.root / 'kernel').mkdir()
        self.config = {
            'module_kinds': {
                'roots': ['contracts', 'kernel'],
                'type_only': ['contracts/**', '**/types.ts', '**/*_types.ts'],
                'tooling': str(ROOT / 'tooling'),
            },
        }

    def write(self, path, source):
        target = self.root / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(source, encoding='utf-8')

    def findings(self, path):
        return [item for item in check_module_kinds(self.root, self.config) if path in item]

    def test_type_only_modules_and_typed_imports_pass(self):
        self.write(
            'contracts/types.ts',
            'export interface Task { id: string }\nexport type Id = string;\n',
        )
        self.write(
            'kernel/run.ts',
            "import type { Task } from '../contracts/types.ts';\n"
            'export function label(task: Task): string {\n  return task.id;\n}\n',
        )
        self.assertEqual(check_module_kinds(self.root, self.config), [])

    def test_type_only_module_rejects_runtime_statements_and_imports(self):
        self.write(
            'contracts/types.ts',
            "import { value } from '../kernel/run.ts';\nexport const count = value;\n",
        )
        findings = self.findings('contracts/types.ts')
        self.assertIn(
            'RULE-MODULE-KINDS-TYPE-ONLY-RUNTIME contracts/types.ts:1: ../kernel/run.ts',
            findings,
        )
        second_line = 'RULE-MODULE-KINDS-TYPE-ONLY-RUNTIME contracts/types.ts:2:'
        self.assertTrue(any(item.startswith(second_line) for item in findings))

    def test_implementation_files_cannot_declare_or_reexport_types(self):
        self.write(
            'contracts/types.ts',
            'export interface Task { id: string }\n',
        )
        self.write(
            'kernel/run.ts',
            'interface Local { id: string }\n'
            'type Alias = string;\n'
            'enum Mode { On }\n'
            "export type { Task } from '../contracts/types.ts';\n"
            'export const name = "ok";\n',
        )
        findings = self.findings('kernel/run.ts')
        self.assertIn('RULE-MODULE-KINDS-DECLARATION kernel/run.ts:1: InterfaceDeclaration', findings)
        self.assertIn('RULE-MODULE-KINDS-DECLARATION kernel/run.ts:2: TypeAliasDeclaration', findings)
        self.assertIn('RULE-MODULE-KINDS-DECLARATION kernel/run.ts:3: EnumDeclaration', findings)
        self.assertIn('RULE-MODULE-KINDS-TYPE-REEXPORT kernel/run.ts:4: ExportDeclaration', findings)

    def test_implementation_must_type_import_contracts(self):
        self.write('contracts/types.ts', 'export interface Task { id: string }\n')
        self.write(
            'kernel/run.ts',
            "import { Task } from '../contracts/types.ts';\nexport const id: Task = { id: 'a' };\n",
        )
        self.assertIn(
            "RULE-MODULE-KINDS-RUNTIME-TYPE-IMPORT kernel/run.ts:1: ../contracts/types.ts",
            self.findings('kernel/run.ts'),
        )

    def test_type_only_module_rejects_imports_of_implementation(self):
        self.write('kernel/run.ts', 'export const value = 1;\n')
        self.write(
            'contracts/types.ts',
            "import type { value } from '../kernel/run.ts';\nexport type Value = typeof value;\n",
        )
        self.assertIn(
            "RULE-MODULE-KINDS-TYPE-ONLY-IMPORT contracts/types.ts:1: ../kernel/run.ts",
            self.findings('contracts/types.ts'),
        )

    def test_missing_tooling_fails_closed(self):
        self.config['module_kinds']['tooling'] = str(self.root / 'missing')
        self.assertTrue(check_module_kinds(self.root, self.config)[0].startswith('RULE-MODULE-KINDS-TOOLCHAIN'))


if __name__ == '__main__':
    unittest.main()
