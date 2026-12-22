import json
import tempfile
import unittest
from pathlib import Path

from cli import run


class CliTests(unittest.TestCase):
    def setUp(self):
        self.workspace = tempfile.TemporaryDirectory()
        self.addCleanup(self.workspace.cleanup)
        self.root = Path(self.workspace.name).resolve()

    def test_plugins_and_commands_are_selected_by_config(self):
        plugin = self.root / 'sample_plugin.py'
        plugin.write_text('def check(root, config):\n    return ["PLUGIN-FINDING " + config["format"]]\n', encoding='utf-8')
        config = {
            'format': 'engineering-rules/v1',
            'checks': [],
            'plugins': ['sample_plugin.py'],
            'commands': [{'name': 'true-command', 'command': ['python3', '-c', 'pass']}],
            '_config_root': str(self.root),
        }
        self.assertEqual(run(self.root, config), ['PLUGIN-FINDING engineering-rules/v1'])

    def test_unknown_checks_fail_closed(self):
        config = {'checks': ['missing-check'], 'plugins': [], 'commands': []}
        self.assertEqual(run(self.root, config), ['RULES-UNKNOWN-CHECK missing-check'])


if __name__ == '__main__':
    unittest.main()
