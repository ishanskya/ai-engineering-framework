import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch

from ai_eng import explore


class ExploreTests(unittest.TestCase):
    def test_requires_evidence_and_distinct_devices(self):
        data = {"status": "PASS", "targets": ["iOS", "ios "], "evidence": "Checked"}
        for area in ("compatibility", "physical"):
            self.assertEqual(explore.assess(area, data)["status"], "BLOCKED")
        self.assertEqual(explore.assess("visual", {**data, "evidence": " "})["status"], "BLOCKED")
        self.assertEqual(explore.assess("offline", {**data, "status": "FAIL"})["status"], "FAIL")

    def test_noninteractive_no_false_pass(self):
        with tempfile.TemporaryDirectory() as tmp, patch("ai_eng.explore.probe", return_value={}):
            report = {"areas": explore.collect({}, Path(tmp), "APP-1")}
            self.assertEqual(len(report["areas"]), 6)
            self.assertTrue(all(r["status"] == "BLOCKED" for r in report["areas"].values()))

    def test_single_agent_excludes_hardware_and_adapter(self):
        with (
            tempfile.TemporaryDirectory() as tmp,
            patch("ai_eng.explore.probe", return_value={}) as agent,
        ):
            config = {"explore": {"visual": []}}
            report = explore.collect(config, Path(tmp), "APP-1")
            agent.assert_called_once()
            self.assertEqual(
                set(agent.call_args.args[2]), set(explore.CHARTERS) - {"visual", "physical"}
            )
            self.assertEqual(report["physical"]["status"], "BLOCKED")

    def test_baseline_failure_blocks(self):
        with tempfile.TemporaryDirectory() as tmp, patch("ai_eng.explore.probe") as agent:
            config = {
                "explore_use_qa_checks": True,
                "qa_checks": [[sys.executable, "-c", "exit(1)"]],
            }
            report = explore.collect(config, Path(tmp), "APP-1")
            agent.assert_not_called()
            self.assertTrue(all(r["status"] == "BLOCKED" for r in report.values()))

    def test_simulator_scope(self):
        with (
            tempfile.TemporaryDirectory() as tmp,
            patch("ai_eng.explore.probe", return_value={}) as agent,
        ):
            report = explore.collect(
                {"explore_physical": False, "explore_screen_reader": False}, Path(tmp), "APP-1"
            )
            self.assertEqual(len(report), 5)
            self.assertNotIn("physical", report)
            self.assertIn("focus order", agent.call_args.args[2]["accessibility"])
            self.assertIn("outside scope", agent.call_args.args[2]["accessibility"])
            self.assertIn("physical", explore.CHARTERS)

    def test_runner_contract(self):
        with tempfile.TemporaryDirectory() as tmp:
            reply = json.dumps(
                {
                    "status": "PASS",
                    "targets": ["phone", "tablet"],
                    "physical": True,
                    "evidence": "Simulated evidence",
                }
            )
            cmd = [sys.executable, "-c", f"print({reply!r})"]
            assertions = explore.collect(
                {"explore": dict.fromkeys(explore.CHARTERS, cmd)}, Path(tmp), "APP-1"
            )
            self.assertTrue(all(r["status"] == "PASS" for r in assertions.values()))
            self.assertIn("reason", explore.automated([sys.executable, "-c", "exit(1)"], Path(tmp)))


class JiraExploreTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.j = AsyncMock()
        self.j.s = {"dev": "In Progress"}
        rows = [
            {
                "key": f"APP-{n}",
                "fields": {
                    "summary": "test",
                    "issuetype": {"name": kind},
                    "status": {"name": "In Progress"},
                },
            }
            for n, kind in enumerate(["Story", "Test", "Test Case", "Bug", "Task"])
        ]
        rows[-1]["fields"]["labels"] = ["exploratory-test"]
        self.j.active.return_value = (2, rows)
        self.j.assigned.return_value = rows[:2] + rows[3:4]
        self.assertTrue(explore.is_test(rows[-1], {}))
        self.data = {
            k: {"status": "PASS", "evidence": "complete", "targets": ["phone"]}
            for k in explore.CHARTERS
        }
        self.config = {"jira_url": "https://example.test"}

    async def execute(self):
        with patch.object(explore, "collect", return_value=self.data):
            await explore.run(self.j, self.config, self.root, "abc")

    async def test_only_assigned_test_done(self):
        await self.execute()
        self.j.move.assert_awaited_once_with(["APP-1"], "dev", "done")
        self.j.defect.assert_not_called()

    async def test_failure_filed_before_done(self):
        self.data["offline"]["status"] = "FAIL"
        self.j.defect.return_value = ("APP-42", True)
        with self.assertRaisesRegex(RuntimeError, "APP-1"):
            await self.execute()
        self.j.move.assert_awaited_once_with(["APP-1"], "dev", "done")
        self.assertEqual(self.j.defect.await_args.args[1], "APP-1")
        report = json.loads(next(self.root.rglob("*.json")).read_text())
        self.assertTrue(report["done"])
        self.assertEqual(report["areas"]["offline"]["bug"], "APP-42")

    async def test_blocked_stays_open(self):
        self.data["physical"]["status"] = "BLOCKED"
        with self.assertRaises(RuntimeError):
            await self.execute()
        self.j.move.assert_not_called()

    async def test_jira_outage_preserves_evidence(self):
        self.data["visual"]["status"] = "FAIL"
        self.j.defect.side_effect = RuntimeError("Jira unavailable")
        with self.assertRaisesRegex(RuntimeError, "unavailable"):
            await self.execute()
        self.j.move.assert_not_called()
        self.assertTrue(next(self.root.rglob("*.json")).exists())
