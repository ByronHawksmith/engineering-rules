import tempfile
import unittest
from pathlib import Path

from test_files import write_fixture

from code_metrics_js import js_metrics
from duplication_policy import check_duplication
from language_policy import check_language
from naming_policy import check_naming


class EngineeringRuleTests(unittest.TestCase):
    def setUp(self):
        workspace = tempfile.TemporaryDirectory()
        self.addCleanup(workspace.cleanup)
        self.root = Path(workspace.name).resolve()
        for directory in ('apps', 'packages', 'scripts'):
            (self.root / directory).mkdir()

    def test_flags_placeholder_short_and_generic_names(self):
        write_fixture(
            self.root,
            'scripts/valid.ts',
            'const data = 1;\nconst x = 2;\nexport function ok() {\n  return data + x;\n}\n',
        )
        findings = check_naming(self.root)
        self.assertIn('RULE-NAME-PLACEHOLDER scripts/valid.ts:1: binding data', findings)
        self.assertIn('RULE-NAME-SHORT scripts/valid.ts:2: binding x', findings)

    def test_flags_generic_module_filename(self):
        write_fixture(self.root, 'scripts/utils.ts', 'export const one = 1;\n')
        findings = check_naming(self.root)
        self.assertIn('RULE-FILE-NAME scripts/utils.ts: generic filename utils.ts', findings)

    def test_flags_non_erasable_unsafe_and_suppressed_code(self):
        source = (
            '/* @ts-ignore */\n'
            'export const anyValue: any = 1;\n'
            'export enum Mode { A }\n'
            'export const legacy = () => {\n'
            '  var old = 1;\n'
            '  debugger;\n'
            '  return old;\n'
            '};\n'
            'export function inspect() {\n'
            '  return arguments;\n'
            '}\n'
        )
        write_fixture(self.root, 'packages/engineering/bad.ts', source)
        findings = check_language(self.root)
        for label in ('SUPPRESSION', 'IDENTIFIER packages/engineering/bad.ts:2: any', 'NON_ERASABLE'):
            self.assertTrue(any(label in item for item in findings), label)
        self.assertTrue(any('IDENTIFIER packages/engineering/bad.ts:5: var' in item for item in findings))
        self.assertTrue(any('IDENTIFIER packages/engineering/bad.ts:6: debugger' in item for item in findings))
        self.assertTrue(any('IDENTIFIER packages/engineering/bad.ts:10: arguments' in item for item in findings))

    def test_flags_inline_type_imports_and_python_dynamic_calls(self):
        write_fixture(
            self.root,
            'apps/good.ts',
            "import { type Thing, actual } from './actual.ts';\nexport const count = actual;\n",
        )
        write_fixture(self.root, 'scripts/eval_bad.py', "def run():\n    return eval('1')\n")
        findings = check_language(self.root)
        self.assertTrue(any(item.startswith('RULE-LANGUAGE-INLINE_TYPE apps/good.ts:1:') for item in findings))
        self.assertIn('RULE-LANGUAGE-PYTHON-CALL scripts/eval_bad.py:2: eval', findings)

    def test_allows_clean_language_code(self):
        source = (
            "import type { Thing } from './types.ts';\n"
            'export function narrow(input: unknown): string {\n'
            "  return typeof input === 'string' ? input : '';\n"
            '}\n'
        )
        write_fixture(self.root, 'packages/engineering/clean.ts', source)
        self.assertEqual(check_language(self.root), [])

    def test_duplicate_function_bodies_are_reported(self):
        body = (
            'export function process(value: string): string {\n'
            '  const normalized = value.trim().toLowerCase();\n'
            "  const parts = normalized.split(':').filter(part => part.length > 0);\n"
            "  return parts.join('-');\n"
            '}\n'
        )
        write_fixture(self.root, 'packages/engineering/one.ts', body)
        write_fixture(self.root, 'packages/engineering/two.ts', body)
        findings = check_duplication(self.root)
        self.assertIn(
            'RULE-DUPLICATION packages/engineering/two.ts:1:process duplicates '
            'packages/engineering/one.ts:1:process',
            findings,
        )

    def test_small_wrappers_and_protocol_stubs_are_not_duplicates(self):
        wrapper = 'export function {}(value: string): string {{\n  return value.trim();\n}}\n'
        write_fixture(self.root, 'packages/engineering/one.ts', wrapper.format('first'))
        write_fixture(self.root, 'packages/engineering/two.ts', wrapper.format('second'))
        protocol = (
            'from typing import Protocol\n\n'
            'class Reader(Protocol):\n'
            '    def first(self) -> int: ...\n\n'
            '    def second(self) -> int: ...\n'
        )
        write_fixture(self.root, 'scripts/protocol.py', protocol)
        self.assertEqual(check_duplication(self.root), [])

    def test_method_signatures_in_inline_types_are_not_functions(self):
        source = (
            'export default {\n'
            '  async fetch(env: { takeLastUnit(): Promise<boolean> | boolean }) {\n'
            '    const available = await env.takeLastUnit();\n'
            "    return available ? 'ok' : 'empty';\n"
            '  },\n'
            '};\n'
        )
        names = [item['name'] for item in js_metrics(source)['functions']]
        self.assertEqual(names, ['fetch'])


if __name__ == '__main__':
    unittest.main()
