import pathlib
import subprocess
import sys
import tempfile
import unittest

from ai_eng.cli import init
from ai_eng.workflow import checks


class Tests(unittest.TestCase):
    def test_init_profiles_and_preserve(self):
        for profile in ("generic", "python-react-native"):
            with tempfile.TemporaryDirectory() as d:
                p = pathlib.Path(d)
                init(p, profile)
                config = p / ".ai-engineering/config.toml"
                original = config.read_text()
                config.write_text("custom")
                init(p, profile)
                self.assertEqual(config.read_text(), "custom")
                self.assertEqual(len(list((p / ".codex/agents").glob("*.toml"))), 0)
                self.assertIn("base", __import__("tomllib").loads(original))

    def test_checks_fail_closed(self):
        with self.assertRaises(RuntimeError):
            checks([], ".")
        with self.assertRaises(subprocess.CalledProcessError):
            checks([[sys.executable, "-c", "raise SystemExit(1)"]], ".")
        checks([[sys.executable, "-c", "pass"]], ".")
