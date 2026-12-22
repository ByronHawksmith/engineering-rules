import tempfile
import unittest
from pathlib import Path

from test_files import write_fixture

from code_quality import check_code_quality, scan_file, write_baseline


class CodeQualityTests(unittest.TestCase):
    def setUp(self):
        self.workspace = tempfile.TemporaryDirectory()
        self.addCleanup(self.workspace.cleanup)
        self.root = Path(self.workspace.name).resolve()
        (self.root / 'scripts').mkdir()

    def test_accepts_small_clean_python_and_javascript(self):
        write_fixture(self.root, 'src/small.py', 'def small():\n    return 1\n')
        write_fixture(self.root, 'src/small.js', 'export function small() {\n  return 1;\n}\n')
        self.assertEqual(check_code_quality(self.root), [])

    def test_rejects_file_over_250_lines(self):
        write_fixture(self.root, 'src/long.py', 'value = 1\n' * 251)
        errors = check_code_quality(self.root)
        self.assertIn('CODE-FILE-LINES src/long.py: 251 > 250', errors)

    def test_rejects_python_function_over_30_lines(self):
        write_fixture(self.root, 'src/long.py', 'def long():\n' + '    value = 1\n' * 31)
        errors = check_code_quality(self.root)
        self.assertIn('CODE-FUNCTION-LINES src/long.py:1-32 long: 32 > 30', errors)

    def test_rejects_javascript_function_over_30_lines(self):
        source = 'export function long() {\n' + '  const value = 1;\n' * 31 + '}\n'
        write_fixture(self.root, 'src/long.js', source)
        errors = check_code_quality(self.root)
        self.assertIn('CODE-FUNCTION-LINES src/long.js:1-33 long: 33 > 30', errors)

    def test_rejects_typescript_function_over_limit_with_return_type(self):
        source = (
            'export function long<T>(value: T): { result: T } {\n'
            + '  const item = value;\n' * 30
            + '  return { result: item };\n}\n'
        )
        write_fixture(self.root, 'src/long.ts', source)
        errors = check_code_quality(self.root)
        self.assertTrue(any(item.startswith('CODE-FUNCTION-LINES src/long.ts:1-33 long') for item in errors), errors)

    def test_rejects_long_line(self):
        write_fixture(self.root, 'src/line.py', 'value = "' + 'x' * 130 + '"\n')
        errors = check_code_quality(self.root)
        self.assertTrue(any(item.startswith('CODE-LINE-LENGTH src/line.py:1:') for item in errors))

    def test_rejects_deep_control_nesting(self):
        source = ''.join('    ' * depth + 'if True:\n' for depth in range(5))
        write_fixture(self.root, 'src/nested.py', source + '    ' * 5 + 'pass\n')
        errors = check_code_quality(self.root)
        self.assertIn('CODE-NESTING src/nested.py: 5 > 4', errors)

    def test_rejects_unclear_declaration_name(self):
        write_fixture(self.root, 'src/bad.py', 'def BadName():\n    return 1\n')
        errors = check_code_quality(self.root)
        self.assertIn('CODE-NAME src/bad.py:1: function BadName must be snake_case', errors)

    def test_rejects_unclear_javascript_function_name(self):
        write_fixture(self.root, 'src/bad.js', 'export function BadName() {\n  return 1;\n}\n')
        errors = check_code_quality(self.root)
        self.assertIn('CODE-NAME src/bad.js:1: function BadName must be camelCase', errors)

    def test_baseline_allows_existing_debt_but_not_growth(self):
        path = 'src/legacy.py'
        write_fixture(self.root, path, 'value = 1\n' * 251)
        write_baseline(self.root)
        self.assertEqual(check_code_quality(self.root), [])
        write_fixture(self.root, path, 'value = 1\n' * 252)
        self.assertIn('CODE-FILE-LINES src/legacy.py: 252 > 250', check_code_quality(self.root))

    def test_baseline_ratchets_function_length_and_count(self):
        body = 'def long():\n' + '    value = 1\n' * 31
        write_fixture(self.root, 'src/legacy.py', body)
        write_baseline(self.root)
        self.assertEqual(check_code_quality(self.root), [])
        write_fixture(self.root, 'src/legacy.py', body + '\n' + body)
        errors = check_code_quality(self.root)
        self.assertTrue(any(item.startswith('CODE-FUNCTION-LINES src/legacy.py:1-32 long') for item in errors))

    def test_scanner_ignores_literals_comments_and_regex_braces(self):
        source = (
            '// function fake() {\n'
            'export function real() {\n'
            '  const pattern = /a{1,2}/;\n'
            '  const text = `brace { and ${pattern} }`;\n'
            '  return text;\n'
            '}\n'
        )
        path = write_fixture(self.root, 'src/literals.js', source)
        self.assertEqual(scan_file(self.root, path), [])
        self.assertEqual(check_code_quality(self.root), [])

    def test_rejects_unmatched_javascript_bracket(self):
        write_fixture(self.root, 'src/broken.js', 'export function broken() {\n  return 1;\n')
        errors = check_code_quality(self.root)
        self.assertIn('CODE-SYNTAX src/broken.js:1: unmatched bracket', errors)


if __name__ == '__main__':
    unittest.main()
