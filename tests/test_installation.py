import subprocess
import tempfile
import unittest
from pathlib import Path

from ai_eng import project
from ai_eng.cli import init


class Installation(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.makefile = self.root / "Makefile"

    def preview(self, *targets):
        result = subprocess.run(
            ["make", "-n", *targets], cwd=self.root, capture_output=True, text=True, check=True
        )
        self.assertNotIn("overriding", result.stderr)
        return result.stdout

    def test_existing_targets_win(self):
        self.makefile.write_text("QA format-check:\n\t@echo existing\nqa:\n\t@echo custom\n")
        for _ in range(2):
            init(self.root, "generic", False)
        self.assertEqual(self.preview("QA", "format-check").count("echo existing"), 2)
        self.assertIn("echo custom", self.preview("qa"))
        self.assertIn("ai-eng qa", self.preview("ai-qa"))
        self.assertIn("ai-eng format-check", self.preview("ai-format-check"))

    def test_no_default_writes_and_no_duplicate_commands(self):
        init(self.root, "generic", False)
        self.assertIn("ai-eng status", self.preview())
        for command in (
            "start",
            "review",
            "develop",
            "approve",
            "format",
            "format-check",
            "check",
            "security",
            "qa",
            "QA",
        ):
            self.assertEqual(self.preview(command).count("ai-eng " + command.lower()), 1)

    def test_collision_does_not_edit_makefile(self):
        text = "ai-check:\n\t@echo local\n"
        self.makefile.write_text(text)
        with self.assertRaisesRegex(RuntimeError, "collision"):
            init(self.root, "generic", False)
        self.assertEqual(self.makefile.read_text(), text)

    def test_regex_config_round_trip(self):
        import tomllib

        rules = {"formatters": {r".*\.py": ["ruff", "format", "--"]}}
        self.assertEqual(tomllib.loads(project.config_text(rules)), rules)
