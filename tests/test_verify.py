import tempfile
import unittest
from pathlib import Path

from verify import check_documents


class DocumentChecks(unittest.TestCase):
    def setUp(self):
        workspace = tempfile.TemporaryDirectory()
        self.addCleanup(workspace.cleanup)
        self.root = Path(workspace.name).resolve()
        (self.root / "docs").mkdir()
        self.write(
            "README.md",
            "[Agent guide](AGENTS.md)\n[Requirements](docs/REQUIREMENTS.md)\n"
            "[Roadmap](docs/ROADMAP.md)\n",
        )
        self.write("AGENTS.md", "[Roadmap](docs/ROADMAP.md#not-checked)\n")
        self.write("docs/REQUIREMENTS.md", "| R01 | observable behavior | M0 |\n")
        self.write("docs/ROADMAP.md", "| M0. Evaluation | Result |\n")

    def write(self, path, text):
        (self.root / path).write_text(text, encoding="utf-8")

    def test_accepts_indexed_documents_and_known_milestones(self):
        self.assertEqual(check_documents(self.root), [])

    def test_rejects_missing_link_target(self):
        self.write("AGENTS.md", "[Missing](docs/MISSING.md)")
        self.assertEqual(check_documents(self.root), ["DOC-LINK AGENTS.md: docs/MISSING.md"])

    def test_rejects_links_outside_repository(self):
        self.write("AGENTS.md", "[Outside](../README.md)")
        self.assertEqual(check_documents(self.root), ["DOC-LINK AGENTS.md: ../README.md"])

    def test_requires_every_top_level_document_in_index(self):
        self.write("docs/EXTRA.md", "Extra context")
        self.assertEqual(check_documents(self.root), ["DOC-INDEX docs/EXTRA.md"])

    def test_rejects_unknown_milestone(self):
        self.write("docs/REQUIREMENTS.md", "| R01 | observable behavior | M9 |\n")
        self.assertEqual(check_documents(self.root), ["REQ-MILESTONE R01: M9"])

    def test_rejects_duplicate_requirement(self):
        self.write("docs/REQUIREMENTS.md", "| R01 | first behavior | M0 |\n| R01 | second behavior | M0 |\n")
        self.assertEqual(check_documents(self.root), ["REQ-DUPLICATE R01"])

    def test_accepts_decimal_milestone_phase(self):
        self.write("docs/ROADMAP.md", "| M0. Evaluation | Result |\n| M3.5. Decompose | Result |\n")
        self.write("docs/REQUIREMENTS.md", "| R16 | decomposition | M3.5 |\n")
        self.assertEqual(check_documents(self.root), [])
