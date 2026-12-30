import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from ai_eng import project
from ai_eng.cli import init


class Isolation(unittest.TestCase):
    def test_two_projects(self):
        with tempfile.TemporaryDirectory() as tmp:
            a, b = Path(tmp) / "a", Path(tmp) / "b"
            a.mkdir()
            b.mkdir()
            with patch.dict(
                os.environ, {"CODEX_HOME": str(Path(tmp) / "global"), "JIRA_TOKEN": "foreign"}
            ):
                for root in (a, b):
                    (root / "Makefile").write_text("test:\n\ttrue\n")
                    (root / "pyproject.toml").write_text('[project]\nname="example"\n')
                    init(root, "generic")
                    self.assertTrue((root / "Makefile").read_text().startswith("test:\n\ttrue\n"))
                    self.assertIn("include .ai-engineering/ai.mk", (root / "Makefile").read_text())
                    self.assertEqual(
                        (root / "pyproject.toml").read_text(), '[project]\nname="example"\n'
                    )
                self.assertNotEqual(
                    project.environment(a)["CODEX_HOME"], project.environment(b)["CODEX_HOME"]
                )
                self.assertNotIn("JIRA_TOKEN", project.environment(a))
                self.assertFalse((Path(tmp) / "global").exists())
                (project.runtime(a) / "auth.json").write_text("dummy")
                self.assertFalse((project.runtime(b) / "auth.json").exists())
                with (
                    patch("subprocess.run") as run,
                    patch.object(project, "codex_binary", return_value="codex"),
                ):
                    project.mcp(b, ["login", "atlassian"])
                    self.assertEqual(run.call_args.args[0], ["codex", "mcp", "login", "atlassian"])
                    self.assertEqual(
                        run.call_args.kwargs["env"]["CODEX_HOME"], str(project.runtime(b))
                    )


class CodexLookup(unittest.TestCase):
    def test_editor_path(self):
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, {"PATH": tmp}):
            bundled = Path(tmp) / "bundled-cli"
            with patch.object(project, "BUNDLED_CODEX", bundled):
                with self.assertRaisesRegex(SystemExit, "Codex CLI unavailable"):
                    project.codex_binary()
                bundled.touch(mode=0o700)
                self.assertEqual(project.codex_binary(), str(bundled))
                (Path(tmp) / "codex").touch(mode=0o700)
                self.assertEqual(project.codex_binary(), "codex")
