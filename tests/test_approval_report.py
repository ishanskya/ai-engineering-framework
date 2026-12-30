import json
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from ai_eng import cli, workflow


class ApprovalTests(unittest.TestCase):
    @patch.object(workflow, "git", return_value="a.py\0other.txt\0")
    def test_changed_files_only(self, git):
        config = {"format_checks": {r".*\.py": ["ruff", "format", "--check", "--"]}}
        with patch.object(
            subprocess, "run", side_effect=subprocess.CalledProcessError(1, "ruff")
        ) as run:
            with self.assertRaisesRegex(RuntimeError, "Formatting check failed"):
                workflow.check_formatting(config, {"head": "old", "tree": "new"})
            run.assert_called_once_with(["ruff", "format", "--check", "--", "a.py"], check=True)

    def test_pending_jira(self):
        with tempfile.TemporaryDirectory() as folder:
            state = Path(folder) / "ai-engineering"
            state.mkdir()
            (state / "delivery.json").write_text(json.dumps({"commit": "abc", "keys": ["APP-1"]}))
            with (
                patch.object(workflow, "git", side_effect=[folder, "abc"]),
                patch.object(cli.project, "load", return_value={"base": "develop"}),
            ):
                report = cli.approval_report(RuntimeError("Unavailable"))
            for text in ("Merged", "Jira", "APP-1", "Unavailable", "resume with make approve"):
                self.assertIn(text, report)


class SecurityReportTests(unittest.IsolatedAsyncioTestCase):
    async def test_backlog_created_and_existing(self):
        from unittest.mock import AsyncMock

        from ai_eng.jira import Jira

        call = AsyncMock(return_value={"key": "APP-22"})
        jira = Jira({"project": "APP", "statuses": {}, "sprint_field": "customfield_12"}, call)
        jira.search = AsyncMock(side_effect=[[], [{"key": "APP-22"}]])
        self.assertEqual(await jira.defect("example"), ("APP-22", True))
        self.assertEqual(await jira.defect("example"), ("APP-22", False))
        call.assert_awaited_once()
        extra = call.await_args.kwargs["additional_fields"]
        self.assertEqual(extra["priority"]["name"], "High")
        self.assertNotIn("customfield_12", extra)
