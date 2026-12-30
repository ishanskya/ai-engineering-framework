import subprocess
import tempfile
import unittest
from pathlib import Path

from ai_eng.cli import init
from ai_eng.testing import context


class Selection(unittest.TestCase):
    def test_qa_gates(self):
        prompt = context(
            {"checks": [["make", "test"], ["make", "build"]], "qa_checks": [["maestro"]]}
        )
        self.assertIn("Never block QA or file defects for formatting", prompt)
        for command in ("test", "build", "maestro"):
            self.assertIn(f'"{command}"', prompt)

    def test_make(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            p = root / "Makefile"
            p.write_text("hello:\n\t@echo original\n")
            init(root, "generic")
            init(root, "generic")
            self.assertEqual(p.read_text().count("include .ai-engineering/ai.mk"), 1)
            self.assertEqual(
                subprocess.check_output(["make"], cwd=root, text=True).strip(), "original"
            )
            self.assertIn(
                "ai-eng qa", subprocess.check_output(["make", "-n", "ai-qa"], cwd=root, text=True)
            )
