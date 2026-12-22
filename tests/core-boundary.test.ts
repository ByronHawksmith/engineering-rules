import assert from 'node:assert/strict';
import { mkdtempSync, mkdirSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { dirname, join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import test from 'node:test';

import { checkCore, checkPureModule, discoverPureModules } from '../src/js_core_boundary.ts';

const ROOT = resolve(dirname(fileURLToPath(import.meta.url)), '..');

test('discovery finds pure modules and validates module-local imports', () => {
  const workspace = mkdtempSync(join(tmpdir(), 'rules-boundary-'));
  try {
    mkdirSync(join(workspace, 'pure'));
    writeFileSync(join(workspace, 'pure', 'a.ts'), 'export const a = 1;\n');
    writeFileSync(join(workspace, 'pure', 'b.ts'), "import { a } from './a.ts';\nexport const b = a;\n");
    const modules = discoverPureModules(workspace, ['pure']);
    assert.equal(modules.length, 2);
    assert.deepEqual(checkPureModule(join(workspace, 'pure', 'b.ts'), "import { a } from './a.ts';\nexport const b = a;\n", modules), []);
  } finally {
    rmSync(workspace, { recursive: true, force: true });
  }
});

test('core boundary rejects imports and ambient effects even under aliases', () => {
  const source = "import { now } from './clock.ts';\nconst time = Date.now();\n" +
    'const read = fetch;\nconst write = console.log;\n';
  assert.deepEqual(checkCore(source), [
    'ARCH-CORE-IMPORT line 1: from',
    'ARCH-CORE-IMPORT line 1: import',
    'ARCH-CORE-EFFECT line 2: Date',
    'ARCH-CORE-EFFECT line 3: fetch',
    'ARCH-CORE-EFFECT line 4: console',
  ]);
});

test('core boundary rejects dynamic import and runtime function construction', () => {
  const result = checkCore("const load = import('./os.ts');\nconst run = Function('return 1');\n");
  assert.ok(result.includes('ARCH-CORE-IMPORT line 1: import'));
  assert.ok(result.includes('ARCH-CORE-EFFECT line 2: Function'));
});

test('comments strings and template text do not create findings but interpolation is checked', () => {
  const source = "// fetch here is text\nexport const note = 'process and import';\n" +
    'export const made = `open ${Date.now()} now`;\n';
  assert.deepEqual(checkCore(source), ['ARCH-CORE-EFFECT line 3: Date']);
});
