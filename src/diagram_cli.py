"""Command-line entry point for deterministic C4 architecture diagrams."""

from __future__ import annotations

import argparse
from pathlib import Path
import subprocess
import sys

from c4_manifest import DiagramError
from diagrams import _stage, build_plan, compare_outputs, extra_outputs, remove_extra_outputs, write_outputs


def parse_args(argv: list[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description='Generate deterministic C4 diagram SVGs and explorer HTML.')
    parser.add_argument('--root', default='.', help='Repository root (default: current directory)')
    parser.add_argument('--config', default='engineering/diagrams.json', help='Diagram manifest path')
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument('--check', action='store_true', help='Fail if generated outputs are missing or stale')
    action.add_argument('--write', action='store_true', help='Write generated outputs')
    parser.add_argument('--stage', action='store_true', help='Stage changed and removed outputs with git')
    return parser.parse_args(argv)


def check_mode(root: Path, config: str) -> int:
    manifest, outputs = build_plan(root, config)
    findings = compare_outputs(root, manifest, outputs)
    if findings:
        for finding in findings:
            print(finding, file=sys.stderr)
        return 1
    print(f'PASS: {len(outputs)} generated C4 diagram outputs current')
    return 0


def write_mode(root: Path, config: str, stage: bool) -> int:
    manifest, outputs = build_plan(root, config)
    extras = extra_outputs(root, manifest, outputs)
    changed = write_outputs(root, outputs)
    remove_extra_outputs(root, extras)
    if stage:
        _stage(root, changed + extras)
    print(f'PASS: wrote {len(changed)} and removed {len(extras)} C4 diagram outputs')
    return 0


def main(argv: list[str] | None = None) -> int:
    try:
        args = parse_args(argv)
        if args.stage and not args.write:
            raise DiagramError('--stage requires --write')
        root = Path(args.root).resolve()
        if args.check:
            return check_mode(root, args.config)
        return write_mode(root, args.config, args.stage)
    except (DiagramError, OSError, subprocess.SubprocessError) as error:
        print(f'DIAGRAM-ERROR: {error}', file=sys.stderr)
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
