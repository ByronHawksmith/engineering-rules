from dataclasses import replace
import shutil
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from dependency_policy import Direct, Package, Review, Snapshot, assess_dependencies, check_factory_runtime

SOURCE = 'fixture-registry'
DIRECT = Direct('synthetic_client', '1.0', 'runtime')
CLIENT = Package('synthetic_client', '1.0', SOURCE, 'a' * 64, ())
HELPER_PACKAGE = Package('synthetic_codec', '1.2', SOURCE, 'b' * 64, ())
BASE = Snapshot((), ())
ADAPTER = Snapshot((DIRECT,), (CLIENT,))
REVIEW = Review(
    CLIENT, DIRECT, 'adapter', 'fixture-owner', 'required integration',
    'no standard-library client', 'drop adapter',
)


def write_tooling_fixture(root):
    source = Path(__file__).resolve().parent / 'fixtures' / 'tooling'
    target = root / 'tooling'
    target.mkdir(parents=True, exist_ok=True)
    for name in ('package.json', 'package-lock.json'):
        shutil.copyfile(source / name, target / name)


def write_runtime_fixture(root):
    write_tooling_fixture(root)
    (root / 'package.json').write_text('{"private":true,"type":"module"}', encoding='utf-8')
    engineering = root / 'packages' / 'engineering'
    engineering.mkdir(parents=True)
    (engineering / 'change.ts').write_text('export const evaluate = () => 1;\n', encoding='utf-8')
    adapter = root / 'apps' / 'cli'
    adapter.mkdir(parents=True)
    composition = adapter / 'main.ts'
    composition.write_text(
        "import { readFileSync } from 'node:fs';\n"
        "import { WorkerEntrypoint } from 'cloudflare:workers';\n"
        "import { evaluate } from '../../packages/engineering/change.ts';\n",
        encoding='utf-8',
    )
    return engineering, composition


class DependencyPolicyTests(unittest.TestCase):
    def check(self, baseline, candidate, *reviews):
        return assess_dependencies(baseline, candidate, reviews, approved_sources={SOURCE})

    def test_blocks_unjustified_direct_utility_addition(self):
        self.assertIn('DEP-REVIEW synthetic_client', self.check(BASE, ADAPTER))
        self.assertIn('DEP-REVIEW synthetic_client', self.check(BASE, ADAPTER, replace(REVIEW, alternatives=' ')))

    def test_approved_exact_adapter_dependency_passes(self):
        self.assertEqual(self.check(BASE, ADAPTER, REVIEW), [])
        self.assertIn('DEP-REVIEW synthetic_client', self.check(BASE, ADAPTER, replace(REVIEW, boundary='core')))

    def test_lock_only_new_transitive_needs_its_own_review(self):
        client = replace(CLIENT, requires=(HELPER_PACKAGE.name,))
        candidate = Snapshot(ADAPTER.manifest, (client, HELPER_PACKAGE))
        reviewed_client = replace(REVIEW, package=client)
        self.assertEqual(self.check(ADAPTER, candidate, reviewed_client), ['DEP-REVIEW synthetic_codec'])
        reviewed_helper = replace(REVIEW, package=HELPER_PACKAGE, direct=None)
        self.assertEqual(self.check(ADAPTER, candidate, reviewed_client, reviewed_helper), [])

    def test_exact_pin_source_and_lifecycle_are_not_inferred_from_a_review(self):
        changed = replace(CLIENT, integrity='c' * 64)
        got = self.check(ADAPTER, Snapshot((DIRECT,), (changed,)), REVIEW)
        self.assertEqual(got, ['DEP-REVIEW synthetic_client'])
        changed = replace(CLIENT, source='unapproved')
        got = self.check(BASE, Snapshot((DIRECT,), (changed,)), replace(REVIEW, package=changed))
        self.assertIn('DEP-SOURCE synthetic_client', got)
        scripted = replace(CLIENT, lifecycle=('install',))
        candidate = Snapshot((DIRECT,), (scripted,))
        self.assertIn('DEP-LIFECYCLE synthetic_client', self.check(BASE, candidate, replace(REVIEW, package=scripted)))
        self.assertEqual(self.check(BASE, candidate, replace(REVIEW, package=scripted, allow_lifecycle=True)), [])

    def test_repository_runtime_declares_no_packages_and_limits_builtins_to_adapters(self):
        with TemporaryDirectory() as workspace:
            root = Path(workspace)
            engineering, composition = write_runtime_fixture(root)
            self.assertEqual(check_factory_runtime(root), [])
            (engineering / 'scenario.ts').write_text(
                "import { WorkerEntrypoint } from 'cloudflare:workers';\n"
                "export const scenario = () => 1;\n",
                encoding='utf-8',
            )
            self.assertEqual(check_factory_runtime(root), [
                'DEP-RUNTIME-IMPORT packages/engineering/scenario.ts:1: cloudflare:workers',
            ])
            (engineering / 'scenario.ts').unlink()
            composition.write_text("import client from 'unreviewed_package';\n", encoding='utf-8')
            (engineering / 'change.ts').write_text(
                "import { now } from 'node:crypto';\n", encoding='utf-8',
            )
            (root / 'requirements.txt').write_text('unreviewed_package==1.0\n', encoding='utf-8')
            (root / 'package.json').write_text(
                '{"private":true,"type":"module","dependencies":{"left-pad":"1.3.0"}}',
                encoding='utf-8',
            )
            self.assertEqual(check_factory_runtime(root), [
                'DEP-RUNTIME-DEPENDENCY package.json:dependencies',
                'DEP-RUNTIME-IMPORT apps/cli/main.ts:1: unreviewed_package',
                'DEP-RUNTIME-IMPORT packages/engineering/change.ts:1: node:crypto',
                'DEP-RUNTIME-MANIFEST requirements.txt',
            ])

    def test_repository_tooling_manifest_and_lock_are_exactly_pinned(self):
        with TemporaryDirectory() as workspace:
            root = Path(workspace)
            write_runtime_fixture(root)
            self.assertEqual(check_factory_runtime(root), [])
            manifest = root / 'tooling' / 'package.json'
            original = manifest.read_text(encoding='utf-8')
            manifest.write_text(original.replace('7.1.2', '7.1.3'), encoding='utf-8')
            self.assertIn(
                'DEP-TOOLING-MANIFEST tooling/package.json: expected reviewed manifest',
                check_factory_runtime(root),
            )
            manifest.write_text(original, encoding='utf-8')
            lock = root / 'tooling' / 'package-lock.json'
            lock.write_text(lock.read_text(encoding='utf-8') + '\n', encoding='utf-8')
            self.assertEqual(
                check_factory_runtime(root),
                ['DEP-TOOLING-LOCK-DIGEST tooling/package-lock.json'],
            )
            lock.unlink()
            (root / 'package-lock.json').write_text('{}', encoding='utf-8')
            self.assertIn('DEP-RUNTIME-MANIFEST package-lock.json', check_factory_runtime(root))

    def test_invalid_graph_has_no_passing_verdict(self):
        no_lock = Snapshot((DIRECT,), ())
        self.assertIn('DEP-LOCK-MISSING synthetic_client', self.check(BASE, no_lock))
        bad_version = Snapshot((replace(DIRECT, version='2.0'),), (CLIENT,))
        self.assertIn('DEP-PIN synthetic_client', self.check(BASE, bad_version))
        unreachable = self.check(BASE, Snapshot((DIRECT,), (CLIENT, HELPER_PACKAGE)))
        self.assertIn('DEP-UNREACHABLE synthetic_codec', unreachable)
        incomplete = Snapshot((DIRECT,), (replace(CLIENT, requires=('missing',)),))
        self.assertIn('DEP-LOCK-MISSING missing', self.check(BASE, incomplete))
