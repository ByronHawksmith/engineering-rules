/** Narrow static boundary check for configured pure TypeScript modules. */

import { readdirSync, readFileSync } from 'node:fs';
import { dirname, join, relative, resolve } from 'node:path';
import { pathToFileURL } from 'node:url';
import { lex } from './js_core_lexer.ts';

const FORBIDDEN = new Set([
  'fetch', 'require', 'process', 'Deno', 'Bun', 'eval', 'Function',
  'setTimeout', 'setInterval', 'setImmediate', 'queueMicrotask', 'console',
  'crypto', 'Date', 'performance', 'WebSocket', 'XMLHttpRequest', 'globalThis',
  'window', 'self', 'navigator', 'localStorage', 'indexedDB', 'random',
]);
const IMPORT_WORDS = new Set(['import', 'from', 'require']);
const STATIC_IMPORT = /(?:^|\n)[ \t]*(?:import|export)\s+(?:[^'";]*?\s+from\s+)?['"]([^'"]+)['"][ \t]*;?/g;

function stripAllowedImports(source: string, allowedImports: Set<string>): string {
  return source.replace(STATIC_IMPORT, (match: string, specifier: string) => {
    if (!allowedImports.has(specifier)) return match;
    return match.replace(/[^\n]/g, ' ');
  });
}

function pureImportSpecifiers(path: string, modules: string[]): Set<string> {
  const sourceDir = dirname(path);
  const allowed = new Set<string>();
  for (const target of modules) {
    if (target === path) continue;
    const specifier = relative(sourceDir, target).replaceAll('\\', '/');
    allowed.add(specifier.startsWith('.') ? specifier : `./${specifier}`);
  }
  return allowed;
}

export function checkCore(source: string, allowedImports: Set<string> = new Set<string>()): string[] {
  const tokens = lex(stripAllowedImports(source, allowedImports));
  const findings: [number, string, string][] = [];
  for (const token of tokens) {
    if (IMPORT_WORDS.has(token.value)) findings.push([token.line, 'ARCH-CORE-IMPORT', token.value]);
    else if (FORBIDDEN.has(token.value)) findings.push([token.line, 'ARCH-CORE-EFFECT', token.value]);
  }
  return findings
    .sort((a, b) => a[0] - b[0] || (a[2] < b[2] ? -1 : a[2] > b[2] ? 1 : 0))
    .map(([line, code, name]) => `${code} line ${line}: ${name}`);
}

export function checkPureModule(path: string, source: string, modules: string[]): string[] {
  return checkCore(source, pureImportSpecifiers(path, modules));
}

export function discoverPureModules(root: string, prefixes: string[]): string[] {
  const base = resolve(root);
  const found: string[] = [];
  function walk(directory: string): void {
    let entries: import('node:fs').Dirent[];
    try {
      entries = readdirSync(directory, { withFileTypes: true });
    } catch {
      return;
    }
    for (const entry of entries.sort((a, b) => a.name.localeCompare(b.name))) {
      const path = join(directory, entry.name);
      if (entry.isDirectory()) walk(path);
      else if (entry.isFile() && entry.name.endsWith('.ts')) found.push(path);
    }
  }
  for (const prefix of prefixes) walk(join(base, prefix));
  return found.sort();
}

function main(): number {
  const root = process.argv[2];
  const prefixes = process.argv[3] ? JSON.parse(process.argv[3]) as string[] : [];
  if (!root || !prefixes.length) return 2;
  const modules = discoverPureModules(root, prefixes);
  let count = 0;
  for (const path of modules) {
    const findings = checkPureModule(path, readFileSync(path, 'utf8'), modules);
    for (const finding of findings) console.error(`${relative(resolve(root), path)}: ${finding}`);
    count += findings.length;
  }
  if (count) return 1;
  console.log(`PASS: ${modules.length} pure modules checked`);
  return 0;
}

if (process.argv[1] && import.meta.url === pathToFileURL(resolve(process.argv[1])).href) {
  process.exitCode = main();
}
