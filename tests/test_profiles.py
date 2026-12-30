import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from ai_eng import project, testing
from ai_eng.cli import init


class Profiles(unittest.TestCase):
    def test_wizard(self):
        with (
            tempfile.TemporaryDirectory() as d,
            patch(
                "builtins.input",
                side_effect=["react-native", "fastapi", "maestro", "jest", "pytest", "mysql"],
            ),
        ):
            root = Path(d)
            init(root, "generic", True)
            c = project.load(root)
            self.assertEqual(c["testing"]["integration"], "maestro")
            self.assertEqual(c["testing"]["database"], "mysql")
            self.assertIn(["maestro", "test", ".maestro"], c["qa_checks"])

    def test_detection(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            (root / "package.json").write_text('{"dependencies":{"react":"1"}}')
            self.assertEqual(testing.choose(root, "generic", False)["integration"], "selenium")
