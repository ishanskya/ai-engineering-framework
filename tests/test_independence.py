import tempfile
import unittest
from contextlib import asynccontextmanager
from pathlib import Path
from unittest.mock import AsyncMock, patch

from ai_eng import cli


class IndependentWorkflows(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.state = Path(tmp.name)
        self.other = self.state / "other"
        self.other.mkdir()

    def test_lock_per_checkout_and_workflow(self):
        with cli.workflow_lock("develop", self.state, self.state):
            with self.assertRaises(RuntimeError), cli.workflow_lock("qa", self.state, self.state):
                pass
            with (
                self.assertRaises(RuntimeError),
                cli.workflow_lock("approve", self.state, self.other),
            ):
                pass
            for action in ("qa", "explore"):
                with cli.workflow_lock(action, self.state, self.other):
                    pass

    async def test_pending_state_only_affects_its_own_workflow(self):
        @asynccontextmanager
        async def connect(config):
            yield AsyncMock()

        with (
            patch.object(cli, "connect", connect),
            patch.object(cli.workflow, "check_branch"),
            patch.object(cli.workflow, "clean", return_value=True),
            patch.object(cli.workflow, "git", return_value="abc"),
            patch.object(cli.workflow, "work") as work,
            patch.object(cli.workflow, "qa") as qa,
            patch("ai_eng.explore.run") as explore,
        ):
            (self.state / "qa.json").touch()
            await cli.execute("develop", {}, self.state)
            work.assert_awaited_once()
            (self.state / "delivery.json").touch()
            (self.state / "start.json").touch()
            await cli.execute("qa", {}, self.state)
            qa.assert_awaited_once()
            await cli.execute("explore", {}, self.state)
            explore.assert_awaited_once()
            with self.assertRaisesRegex(RuntimeError, "pending delivery"):
                await cli.execute("develop", {}, self.state)
