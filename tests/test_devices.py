import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from ai_eng.devices import capture
from ai_eng.explore import collect


class DeviceTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.command = ["runner", "{ticket}", "{output}"]

    def generate(self, args, **kwargs):
        self.assertEqual(args[1], "APP-2")
        for name in ("small", "large"):
            folder = Path(args[2]) / name
            folder.mkdir()
            (folder / "result.json").write_text(
                json.dumps({"device": name, "runtime": "iOS", "observed": "retried"})
            )
            (folder / "screen.png").write_bytes(b"\x89PNG\r\n\x1a\n")

    def test_device_evidence(self):
        with patch("ai_eng.devices.subprocess.run", side_effect=self.generate):
            rows = capture(self.root, self.command, "APP-2")
        self.assertEqual(len(rows), 2)
        self.assertEqual({row["device_run"]["device"] for row in rows}, {"small", "large"})

    def test_no_evidence_cannot_pass(self):
        ok = {"status": "PASS", "targets": ["one", "two"], "evidence": "ok"}
        with (
            patch("ai_eng.devices.subprocess.run"),
            patch("ai_eng.explore.probe", return_value={"compatibility": ok}),
        ):
            report = collect({"explore_devices": self.command}, self.root, "APP-2")
        for name in ("compatibility", "physical", "offline", "visual"):
            self.assertEqual(report[name]["status"], "BLOCKED")

    def test_refuse_external_image(self):
        def link(args, **kwargs):
            self.generate(args)
            (Path(args[2]) / "small" / "secret.png").symlink_to(self.root / "other")

        with (
            patch("ai_eng.devices.subprocess.run", side_effect=link),
            self.assertRaises(ValueError),
        ):
            capture(self.root, self.command, "APP-2")
