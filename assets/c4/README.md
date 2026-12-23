# C4 diagram assets

- `includes/C4/` is vendored from `plantuml-stdlib/C4-PlantUML` (MIT, commit recorded in `includes/C4/VENDORED_FROM.txt`). Its license is in `includes/C4/LICENSE`.
- `explorer-template.html` is adapted from the Resilens `c4-diagrams` skill explorer template. The upstream repository is MIT-licensed; its license text is in `LICENSE.resilens`. The skill metadata declared Apache-2.0, so resolve that notice discrepancy before redistributing outside this repository.
- Native PlantUML binaries are not vendored. They are downloaded from pinned GitHub release assets and verified by SHA-256 in `src/c4_plantuml.py`.
