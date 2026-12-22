import sys
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Barrier

from python_architecture import inspect_architecture

ROOT = Path(__file__).resolve().parents[1]
FIXTURE = ROOT / 'tests' / 'fixtures' / 'architecture'
sys.path.insert(0, str(FIXTURE))
try:
    from inventory_adapter import Stock
    from inventory_core import remaining_after
    from inventory_use_case import reserve_last_unit
finally:
    sys.path.remove(str(FIXTURE))

ROLES = {'inventory_core': 'core', 'inventory_use_case': 'application', 'inventory_adapter': 'adapter'}


class PythonArchitectureTests(unittest.TestCase):
    def setUp(self):
        self.sources = {path.stem: path.read_text(encoding='utf-8') for path in FIXTURE.glob('*.py')}

    def test_reference_slice_passes_and_tests_the_concrete_storage_port(self):
        self.assertEqual(inspect_architecture(self.sources, ROLES), [])
        rendezvous = Barrier(2, timeout=2)

        class ConcurrentReaders(Stock):
            def available(self):
                value = super().available()
                rendezvous.wait()
                return value

        store = ConcurrentReaders(1)
        with ThreadPoolExecutor(max_workers=2) as executor:
            results = list(executor.map(lambda _: reserve_last_unit(store), range(2)))
        self.assertEqual(sorted(results), [False, True])
        self.assertEqual(Stock.available(store), 0)

    def test_pure_feature_needs_no_repository_or_platform(self):
        self.assertEqual(inspect_architecture({'inventory_core': self.sources['inventory_core']},
                                              {'inventory_core': 'core'}), [])
        self.assertEqual((remaining_after(1, 1), remaining_after(0, 1)), (0, None))

    def test_core_importing_an_adapter_via_a_forwarding_module_blocks(self):
        self.sources['inventory_core'] += '\nfrom forward import Store as Alias\n'
        self.sources['forward'] = 'from inventory_adapter import Stock as Store\n'
        self.assertIn('ARCH-DEPENDENCY forward:1: core -> inventory_adapter (adapter)',
                      inspect_architecture(self.sources, {**ROLES, 'forward': 'core'}))

    def test_cycle_and_unresolved_import_do_not_pass(self):
        sources = {'one': 'from two import value', 'two': 'import one\nimport undeclared'}
        findings = inspect_architecture(sources, {'one': 'core', 'two': 'core'})
        self.assertIn('ARCH-DEPENDENCY-CYCLE one -> two -> one', findings)
        self.assertIn('ARCH-DEPENDENCY-UNRESOLVED two:2: undeclared', findings)

    def test_dependency_approved_for_adapter_is_still_forbidden_in_core(self):
        extension = '\nimport synthetic_client as client\n'
        self.sources['inventory_adapter'] += extension
        self.assertEqual(inspect_architecture(self.sources, ROLES, adapter_libraries={'synthetic_client'}), [])
        self.sources['inventory_core'] += extension
        result = inspect_architecture(self.sources, ROLES, adapter_libraries={'synthetic_client'})
        self.assertTrue(any(item.startswith('ARCH-CORE-IMPORT inventory_core:') and item.endswith(': synthetic_client')
                            for item in result), result)

    def test_ambient_effect_blocks_even_without_a_runtime_import(self):
        self.sources['inventory_core'] += '\nread = open\n'
        result = inspect_architecture(self.sources, ROLES)
        matches = [
            item for item in result
            if item.startswith('ARCH-CORE-EFFECT inventory_core:') and item.endswith(': open')
        ]
        self.assertTrue(matches, result)
