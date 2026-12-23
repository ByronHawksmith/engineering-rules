/** TypeScript syntax checks for module-role separation. */

import { readFileSync } from 'node:fs';
import { createRequire } from 'node:module';
import { dirname, posix, relative, resolve } from 'node:path';
import { pathToFileURL } from 'node:url';

type Entry = { path: string; role: 'type_only' | 'implementation' };
type Finding = { path: string; line: number; code: string; detail: string };
type FileContext = { root: string; entry: Entry; roles: Map<string, string>; findings: Finding[] };
type PositionApi = { getLineAndCharacterOfPosition(position: number): { line: number } };
type SourceNode = {
  kind: number;
  isTypeOnly?: boolean;
  statements?: Iterable<SourceNode>;
  importClause?: { isTypeOnly?: boolean };
  exportClause?: { elements?: Iterable<{ isTypeOnly?: boolean }> };
  moduleSpecifier?: { text?: string };
  getStart(): number;
  getChildren(): SourceNode[];
};
type SourceFile = SourceNode & PositionApi;
type ModuleApi = {
  API: new () => {
    createSourceFile(name: string, source: string): { sourceFile: SourceFile; dispose(): void };
    close(): void;
  };
};

const kindNames = new Map<number, string>();
const declarationKinds = new Set<number>();
let syntaxKind: Record<string, number> = {};

function kindName(kind: number): string {
  return kindNames.get(kind) ?? String(kind);
}

function kindValue(name: string): number {
  const value = syntaxKind[name];
  if (value === undefined) throw new Error(`missing syntax kind: ${name}`);
  return value;
}

function addFinding(context: FileContext, line: number, code: string, detail: string): void {
  context.findings.push({ path: context.entry.path, line, code, detail });
}

function lineOf(sourceFile: SourceFile, node: SourceNode): number {
  return sourceFile.getLineAndCharacterOfPosition(node.getStart()).line + 1;
}

function resolveTarget(root: string, filePath: string, specifier: string): string | undefined {
  if (!specifier.startsWith('.')) return undefined;
  const target = resolve(root, dirname(filePath), specifier);
  const normalized = relative(root, target).replaceAll('\\', '/');
  return normalized.startsWith('..') ? undefined : posix.normalize(normalized);
}

function checkTypeOnlyImport(context: FileContext, node: SourceNode, line: number): void {
  const specifier = node.moduleSpecifier?.text;
  if (!specifier) return;
  if (!node.importClause?.isTypeOnly) {
    addFinding(context, line, 'RULE-MODULE-KINDS-TYPE-ONLY-RUNTIME', specifier);
    return;
  }
  const target = resolveTarget(context.root, context.entry.path, specifier);
  if (!target || context.roles.get(target) !== 'type_only') {
    addFinding(context, line, 'RULE-MODULE-KINDS-TYPE-ONLY-IMPORT', specifier);
  }
}

function checkImplementationImport(context: FileContext, node: SourceNode, line: number): void {
  const specifier = node.moduleSpecifier?.text;
  if (!specifier) return;
  const target = resolveTarget(context.root, context.entry.path, specifier);
  const targetRole = target ? context.roles.get(target) : undefined;
  if (targetRole === 'type_only' && !node.importClause?.isTypeOnly) {
    addFinding(context, line, 'RULE-MODULE-KINDS-RUNTIME-TYPE-IMPORT', specifier);
  }
  if (node.importClause?.isTypeOnly && targetRole === 'implementation') {
    addFinding(context, line, 'RULE-MODULE-KINDS-TYPE-IMPORT-TARGET', specifier);
  }
}

function hasTypeSpecifier(node: SourceNode): boolean {
  for (const element of node.exportClause?.elements ?? []) {
    if (element.isTypeOnly) return true;
  }
  return false;
}

function checkTypeOnlyExport(context: FileContext, node: SourceNode, line: number): void {
  if (!node.isTypeOnly) {
    addFinding(context, line, 'RULE-MODULE-KINDS-TYPE-ONLY-RUNTIME', kindName(node.kind));
    return;
  }
  const specifier = node.moduleSpecifier?.text;
  if (!specifier) return;
  const target = resolveTarget(context.root, context.entry.path, specifier);
  if (!target || context.roles.get(target) !== 'type_only') {
    addFinding(context, line, 'RULE-MODULE-KINDS-TYPE-ONLY-IMPORT', specifier);
  }
}

function checkImplementationExport(context: FileContext, node: SourceNode, line: number): void {
  if (node.isTypeOnly || hasTypeSpecifier(node)) {
    addFinding(context, line, 'RULE-MODULE-KINDS-TYPE-REEXPORT', kindName(node.kind));
    return;
  }
  const specifier = node.moduleSpecifier?.text;
  if (!specifier) return;
  const target = resolveTarget(context.root, context.entry.path, specifier);
  if (target && context.roles.get(target) === 'type_only') {
    addFinding(context, line, 'RULE-MODULE-KINDS-RUNTIME-TYPE-IMPORT', specifier);
  }
}

function checkTypeOnlyStatement(context: FileContext, node: SourceNode, line: number): void {
  const kind = node.kind;
  if (kind === kindValue('ImportDeclaration')) {
    checkTypeOnlyImport(context, node, line);
  } else if (kind === kindValue('ExportDeclaration')) {
    checkTypeOnlyExport(context, node, line);
  } else if (kind !== kindValue('InterfaceDeclaration') && kind !== kindValue('TypeAliasDeclaration')) {
    if (kind !== kindValue('EmptyStatement')) {
      addFinding(context, line, 'RULE-MODULE-KINDS-TYPE-ONLY-RUNTIME', kindName(kind));
    }
  }
}

function checkImplementationChildren(context: FileContext, sourceFile: SourceFile): void {
  const stack = [...(sourceFile.statements ?? [])];
  while (stack.length > 0) {
    const node = stack.pop();
    if (!node) continue;
    if (declarationKinds.has(node.kind)) {
      addFinding(context, lineOf(sourceFile, node), 'RULE-MODULE-KINDS-DECLARATION', kindName(node.kind));
    }
    stack.push(...node.getChildren());
  }
}

function checkStatement(context: FileContext, sourceFile: SourceFile, statement: SourceNode): void {
  const line = lineOf(sourceFile, statement);
  if (context.entry.role === 'type_only') {
    checkTypeOnlyStatement(context, statement, line);
  } else if (statement.kind === kindValue('ImportDeclaration')) {
    checkImplementationImport(context, statement, line);
  } else if (statement.kind === kindValue('ExportDeclaration')) {
    checkImplementationExport(context, statement, line);
  }
}

function checkSourceFile(context: FileContext, sourceFile: SourceFile): void {
  for (const statement of sourceFile.statements ?? []) {
    checkStatement(context, sourceFile, statement);
  }
  if (context.entry.role === 'implementation') checkImplementationChildren(context, sourceFile);
}

function installKinds(kinds: Record<string, number>): void {
  syntaxKind = kinds;
  for (const [name, value] of Object.entries(kinds)) {
    if (typeof value === 'number') kindNames.set(value, name);
  }
  for (const name of ['InterfaceDeclaration', 'TypeAliasDeclaration', 'EnumDeclaration']) {
    declarationKinds.add(kindValue(name));
  }
}

async function loadTypeScript(tooling: string): Promise<{ sync: ModuleApi; kinds: Record<string, number> }> {
  const require = createRequire(resolve(tooling, 'package.json'));
  const sync = await import(pathToFileURL(require.resolve('typescript/sync')).href) as ModuleApi;
  const astPath = pathToFileURL(require.resolve('typescript/ast')).href;
  const ast = await import(astPath) as { SyntaxKind: Record<string, number> };
  return { sync, kinds: ast.SyntaxKind };
}

function inspectEntries(root: string, api: InstanceType<ModuleApi['API']>, entries: Entry[]): Finding[] {
  const roles = new Map(entries.map(entry => [entry.path, entry.role]));
  const findings: Finding[] = [];
  for (const entry of entries) {
    const absolute = resolve(root, entry.path);
    const file = api.createSourceFile(absolute, readFileSync(absolute, 'utf8'));
    try {
      checkSourceFile({ root, entry, roles, findings }, file.sourceFile);
    } finally {
      file.dispose();
    }
  }
  return findings;
}

async function main(): Promise<number> {
  const [rootArg, toolingArg] = process.argv.slice(2);
  if (!rootArg || !toolingArg) return 2;
  const root = resolve(rootArg);
  const { sync, kinds } = await loadTypeScript(toolingArg);
  installKinds(kinds);
  const entries = JSON.parse(readFileSync(0, 'utf8')) as Entry[];
  const api = new sync.API();
  try {
    const findings = inspectEntries(root, api, entries);
    for (const finding of findings) {
      console.log(`${finding.code} ${finding.path}:${finding.line}: ${finding.detail}`);
    }
  } finally {
    api.close();
  }
  return 0;
}

main().then((code) => process.exit(code)).catch((error: unknown) => {
  console.error(error instanceof Error ? error.message : String(error));
  process.exit(2);
});
