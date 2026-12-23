# engineering-rules

Zero-dependency, deterministic repository rules engine for formatting-adjacent structural checks, architecture boundaries, naming, language restrictions, duplication, dependency policy, security baselines, and document gates.

The engine is modular: each rule family is a separate Python module. A repository supplies an `engineering-rules/v1` JSON configuration selecting checks, rule limits, role maps, plugins, and external formatting/lint commands. No rule implementation belongs to the consuming repository.

## Run

```sh
python3 -B src/cli.py --root /path/to/repository --config /path/to/rules.json
```

`--list-checks` prints built-in checks. Plugins are Python files listed in the config; each exposes `check(root, config) -> list[str]`. External commands are listed with `{name, command}` entries and must return zero.

`module-kinds` enforces type-only versus implementation modules with the TypeScript compiler API. Configure `module_kinds.roots`, `module_kinds.type_only` globs, and `module_kinds.tooling` pointing at the dev tooling directory containing the pinned `typescript` package. It fails closed when Node or that toolchain is unavailable.

## Verify the engine

```sh
PYTHONPATH=src python3 -B -m unittest discover -s tests -p 'test*.py'
node --test tests/*.test.ts
```

The TypeScript boundary checker requires Node with native erasable TypeScript execution. The Python engine has no third-party dependencies.
