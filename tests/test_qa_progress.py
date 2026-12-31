import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock

from ai_eng.qa_progress import verify


class Progress(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        for f in ("a.yaml", "b.yaml"):
            (self.root / f).touch()
        self.config = {
            "checks": [["build"]],
            "qa_checks": [["adapter", "{flow}"]],
            "qa_flow_glob": "*.yaml",
            "qa_retry_driver_errors": True,
        }
        self.data = {}

    def test_retry_only_failed_flow(self):
        failure = subprocess.CalledProcessError(75, "driver")
        checks = Mock(side_effect=[None, None, failure, failure, failure])
        verify(self.config, "APP-1", self.root, self.data, Mock(), checks)
        self.assertEqual(
            [x.args[0][0][-1] for x in checks.call_args_list],
            ["build", "a.yaml", "b.yaml", "b.yaml", "b.yaml"],
        )
        self.assertEqual(list(self.data["warnings"]), ["qa_checks/0/b.yaml"])

    def test_assertion_stops_then_resumes(self):
        checks = Mock(side_effect=[None, None, subprocess.CalledProcessError(1, "assert"), None])
        with self.assertRaises(subprocess.CalledProcessError):
            verify(self.config, "APP-1", self.root, self.data, Mock(), checks)
        verify(self.config, "APP-1", self.root, self.data, Mock(), checks)
        self.assertEqual(checks.call_count, 4)
        self.assertFalse(self.data["warnings"])
