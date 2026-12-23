# engineering-rules

Zero-dependency, deterministic repository rules engine for formatting-adjacent structural checks, architecture boundaries, naming, language restrictions, duplication, dependency policy, security baselines, and document gates.

The engine is modular: each rule family is a separate Python module. A repository supplies an `engineering-rules/v1` JSON configuration selecting checks, rule limits, role maps, plugins, and external formatting/lint commands. No rule implementation belongs to the consuming repository.

## Run

```sh
python3 -B src/cli.py --root /path/to/repository --config /path/to/rules.json
```

`--list-checks` prints built-in checks. Plugins are Python files listed in the config; each exposes `check(root, config) -> list[str]`. External commands are listed with `{name, command}` entries and must return zero.

`module-kinds` enforces type-only versus implementation modules with the TypeScript compiler API. Configure `module_kinds.roots`, `module_kinds.type_only` globs, and `module_kinds.tooling` pointing at the dev tooling directory containing the pinned `typescript` package. It fails closed when Node or that toolchain is unavailable.

## Deterministic C4 diagrams

The engine also ships a deterministic C4 diagram generator. A repository declares one `engineering/diagrams.json` manifest (`c4-diagrams/v1`) covering an optional landscape plus each system's context, container, optional deployment, sequences, and container-level component views. C4-PlantUML includes are vendored; the native PlantUML archive is pinned by version and SHA-256 per supported platform. No Docker, remote renderer, system Java, or floating include is used.

```sh
python3 -B src/diagram_cli.py --root . --config engineering/diagrams.json --write --stage
python3 -B src/diagram_cli.py --root . --config engineering/diagrams.json --check
```

`--write` renders SVGs plus an explorer HTML page and removes unreferenced generated SVGs; `--stage` stages only changed or removed outputs. `--check` fails on missing, stale, or unreferenced generated outputs. The `diagrams` rule check runs the same validation.

Each SVG embeds provenance (diagram id, kind, source path, source SHA-256, vendored include set SHA-256, renderer version, and a content digest over the renderer output). `--check` rerenders every diagram on the current platform, verifies that provenance and the SVG's content digest are intact, and compares the explorer HTML byte-for-byte. PlantUML native geometry can differ slightly between macOS and Linux because of platform font engines, so `--write` keeps an intact SVG whose provenance is current instead of churning bytes across platforms. No timestamps or commit hashes are embedded, and no timestamp, Docker, Java, or remote renderer is used.

Enable the repository hook once:

```sh
git config core.hooksPath .githooks
```

The hook runs the generator and stages changed outputs before each commit. CI must also run the exact pinned `diagram_cli.py --check`.

## Verify the engine

```sh
PYTHONPATH=src python3 -B -m unittest discover -s tests -p 'test*.py'
node --test tests/*.test.ts
```

The TypeScript boundary checker requires Node with native erasable TypeScript execution. The Python engine has no third-party dependencies.
