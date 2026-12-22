import unittest

from core_boundary import check_core


class CoreBoundaryTests(unittest.TestCase):
    def test_accepts_the_declared_pure_standard_library(self):
        source = (
            "from dataclasses import dataclass\nfrom enum import Enum\n"
            "def next_stock(stock):\n    return stock - 1\n"
        )
        self.assertEqual(check_core(source), [])

    def test_rejects_transport_and_ambient_time_even_under_aliases(self):
        source = "import subprocess as shell\nfrom time import time as now\nfrom . import adapter\n"
        self.assertEqual(check_core(source), [
            "ARCH-CORE-IMPORT line 1: subprocess",
            "ARCH-CORE-IMPORT line 2: time",
            "ARCH-CORE-IMPORT line 3: .",
        ])

    def test_rejects_an_effect_even_if_the_builtin_is_aliased(self):
        self.assertEqual(check_core("write = print\nread = open\n"), [
            "ARCH-CORE-EFFECT line 1: print",
            "ARCH-CORE-EFFECT line 2: open",
        ])

    def test_rejects_dynamic_imports_and_unparseable_core(self):
        self.assertEqual(check_core("runtime = __import__('os')\n"), ["ARCH-CORE-EFFECT line 1: __import__"])
        self.assertTrue(check_core("import (")[0].startswith("ARCH-CORE-SYNTAX line 1:"))
