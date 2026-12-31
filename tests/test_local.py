import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, call, patch

from ai_eng import workflow as w
from ai_eng.jira import Jira, pick


def issue(n, state="In Progress", kids=()):
    return {
        "key": f"APP-{n}",
        "fields": {
            "status": {"name": state},
            "issuetype": {"name": "Story"},
            "subtasks": [{"key": f"APP-{x}"} for x in kids],
        },
    }


class Local(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.addCleanup(os.chdir, Path.cwd())
        os.chdir(tmp.name)
        w.git("init", "-q", "-b", "develop")
        w.git("config", "user.name", "Fixture")
        w.git("config", "user.email", "test@example.invalid")
        w.git("commit", "-qm", "base", "--allow-empty")
        self.state = Path(".git")
        self.c = {
            "base": "develop",
            "project": "APP",
            "statuses": {"dev": "In Progress", "qa": "QA", "todo": "To Do"},
            "sprint_field": "customfield_10020",
            "checks": [["true"]],
            "qa_checks": [["true"]],
            "test_paths": [r"tests/test_\w+\.py"],
        }
        self.j = Jira(self.c, AsyncMock())
        self.j.assigned = AsyncMock(return_value=[issue(1)])
        self.j.move = AsyncMock()
        self.result = {"verdict": "PASS", "summary": "ok", "defects": []}

    async def test_develop_scope(self):
        rows = [issue(1, kids=[2]), issue(2)]
        rows[1]["fields"]["issuetype"]["name"] = "Subtask"
        self.j.active = AsyncMock(return_value=(1, rows))
        active = {r["key"]: r for r in rows}
        keys = list(active)
        await w.validate_development(self.j, active, keys)
        rows.append(issue(3))
        with self.assertRaisesRegex(RuntimeError, "Expected one"):
            await w.validate_development(self.j, {**active, "APP-3": rows[-1]}, keys)
        rows[0]["fields"]["issuelinks"] = [
            {"type": {"inward": "is blocked by"}, "inwardIssue": {"key": "APP-4"}}
        ]
        with self.assertRaisesRegex(RuntimeError, "blocked by"):
            await w.validate_development(self.j, active, keys)
        Path("unrelated").touch()
        with self.assertRaisesRegex(RuntimeError, "clean working tree"):
            await w.validate_development(self.j, active, keys)

    async def test_dependency_status(self):
        story = issue(1)
        self.j.s["qa"] = "Testing"
        self.j.active = AsyncMock(return_value=(1, [story]))
        for stage in ("Testing", "Done", "To Do", "In Progress"):
            linked = issue(4, stage)
            story["fields"]["issuelinks"] = [
                {"type": {"inward": "is blocked by"}, "inwardIssue": linked}
            ]
            if stage in ("Testing", "Done"):
                await w.validate_development(self.j, {"APP-1": story}, ["APP-1"])
            else:
                with self.assertRaisesRegex(RuntimeError, "blocked by"):
                    await w.validate_development(self.j, {"APP-1": story}, ["APP-1"])

    async def test_exploration_does_not_block_start(self):
        w.git("switch", "-c", "feature/APP-1")
        test = issue(3)
        test["fields"].update(issuetype={"name": "Task"}, labels=["exploratory-test"])
        todo = issue(1, "To Do")
        self.j.active = AsyncMock(return_value=(1, [test, todo]))
        self.j.assigned.side_effect = [[test], [todo]]
        await w.start(self.j, self.c, self.state)
        self.j.move.assert_awaited_once_with(["APP-1"], "todo", "dev")

    def test_rank(self):
        rows = [issue(1, "To Do", [3]), issue(2, "To Do")]
        self.assertEqual(pick(rows, {"APP-1", "APP-2"}, "To Do"), ["APP-2"])

    async def test_transitions(self):
        j = Jira(
            self.c,
            AsyncMock(side_effect=[{"transitions": [{"id": 1, "to": {"name": "QA"}}]}, None] * 2),
        )
        j.group = AsyncMock(
            side_effect=[[issue(1, kids=[2]), issue(2)], [issue(1, "QA", [2]), issue(2, "QA")]]
        )
        await j.move(["APP-1", "APP-2"], "dev", "qa")
        self.assertEqual(
            [x.kwargs["issueIdOrKey"] for x in j.call.await_args_list],
            ["APP-2", "APP-2", "APP-1", "APP-1"],
        )

    async def test_review_approve(self):
        w.git("switch", "-c", "feature/APP-1")
        Path("app").write_text("new")

        async def work(action):
            await w.work(self.j, self.c, self.state, action)

        with patch.object(w, "agent", return_value=self.result) as agent:
            await work("review")
            agent.assert_called_once()
            Path("app").write_text("other")
            with self.assertRaises(RuntimeError):
                await work("approve")
            Path("app").write_text("new")
            with (
                patch.object(w, "confirm", side_effect=RuntimeError),
                self.assertRaises(RuntimeError),
            ):
                await work("approve")
            self.j.move.assert_not_called()
            self.j.move.side_effect = [RuntimeError("offline"), None]
            with patch.object(w, "confirm"), self.assertRaises(RuntimeError):
                await work("approve")
            await work("approve")
            agent.assert_called_once()
        self.assertEqual(w.branch(), "develop")
        self.assertEqual(w.git("show", "develop:app"), "new")
        self.assertEqual(w.git("rev-list", "--count", "HEAD"), "2")

    async def test_test_only_qa(self):
        w.git("switch", "-c", "qa/manual")
        rows = [issue(1, "QA", [2]), issue(2, "QA"), issue(3, "QA")]
        self.j.active = AsyncMock(return_value=(3, rows))
        self.j.assigned.side_effect = [rows, rows]
        self.j.group = AsyncMock(return_value=rows[:2])

        def agent(role, c, rows, cwd):
            Path("tests").mkdir()
            Path("tests/test_demo.py").write_text("def test_demo(): pass")
            return self.result

        with (
            patch.object(w, "agent", side_effect=agent) as mock,
            patch.object(w, "checks") as check,
        ):
            await w.qa(self.j, self.c, self.state)
            mock.assert_called_once()
            self.assertEqual(check.call_count, 2)
        self.assertTrue(Path("tests/test_demo.py").exists())
        self.assertEqual(
            self.j.move.await_args_list,
            [call(["APP-1", "APP-2"], "qa", "done")],
        )
        self.assertEqual(w.branch(), "qa/manual")
        self.assertEqual(w.git("branch", "--list", "qa/*"), "* qa/manual")
        self.assertEqual(w.git("rev-parse", "HEAD"), w.git("rev-parse", "develop"))

    def test_reject_app(self):
        Path("app.py").write_text("changed")
        with self.assertRaises(RuntimeError):
            w.test_tree(self.c, "HEAD", w.snapshot()["tree"])

    async def test_security_on_demand(self):
        self.j.defect = AsyncMock(return_value=("APP-22", True))
        self.c["jira_url"] = "https://example.test"
        with (
            patch("builtins.print") as output,
            patch.object(
                w,
                "agent",
                return_value={"verdict": "FAIL", "summary": "issue", "defects": ["finding"]},
            ),
            self.assertRaises(RuntimeError),
        ):
            await w.security(self.j, self.c)
        output.assert_any_call(
            "Created (High, backlog) APP-22 — https://example.test/browse/APP-22\n  finding"
        )
        self.j.defect.assert_awaited_once_with("finding")
        self.j.move.assert_not_called()

    async def test_start(self):
        w.git("switch", "-c", "feature/APP-1")
        rows = [issue(1, "To Do", [2]), issue(2, "To Do")]
        self.j.active = AsyncMock(return_value=(3, rows))
        self.j.assigned.side_effect = [[], rows]
        await w.start(self.j, self.c, self.state)
        self.assertEqual(w.branch(), "feature/APP-1")
        self.j.move.assert_awaited_once_with(["APP-1", "APP-2"], "todo", "dev")
        self.assertEqual(w.git("rev-parse", "HEAD"), w.git("rev-parse", "develop"))

    async def test_mcp_pagination_and_board(self):
        rows = [issue(1), issue(2)]
        for row in rows:
            row["fields"]["customfield_10020"] = [{"state": "active", "id": 9, "boardId": 3}]
        jira = Jira(
            {**self.c, "jira_board_id": 3},
            AsyncMock(
                side_effect=[
                    {"issues": rows[:1], "nextPageToken": "two"},
                    {"issues": rows[1:], "isLast": True},
                ]
            ),
        )
        self.assertEqual(await jira.active(), (9, rows))
        self.assertEqual(jira.call.await_args.kwargs["nextPageToken"], "two")

    async def test_failed_qa_never_merges(self):
        w.git("switch", "-c", "qa/manual")
        rows = [issue(1, "QA", [2]), issue(2, "QA"), issue(3, "QA")]
        self.j.active = AsyncMock(return_value=(3, rows))
        self.j.assigned.side_effect = [rows, rows]
        before = w.git("rev-parse", "HEAD")
        with (
            patch.object(w, "agent", return_value=self.result),
            patch.object(w, "checks", side_effect=RuntimeError("device missing")),
            self.assertRaisesRegex(RuntimeError, "device missing"),
        ):
            await w.qa(self.j, self.c, self.state)
        self.assertEqual(w.git("rev-parse", "develop"), before)
        self.j.move.assert_not_called()
        self.assertTrue((self.state / "qa.json").exists())
        self.assertEqual(w.branch(), "qa/manual")

    async def test_resume_only_failed_step(self):
        import subprocess

        w.git("switch", "-c", "qa/resume")
        rows = [issue(1, "QA")]
        self.j.active = AsyncMock(return_value=(3, rows))
        self.j.assigned.return_value = rows
        self.j.group = AsyncMock(return_value=rows)
        self.c.update(
            qa_setup=[["setup"]], checks=[["python-tests"], ["jest"]], qa_checks=[["mobile"]]
        )
        with (
            patch.object(w, "agent", return_value=self.result) as agent,
            patch.object(
                w,
                "checks",
                side_effect=[None, None, None, subprocess.CalledProcessError(1, "mobile"), None],
            ) as checks,
        ):
            with self.assertRaises(subprocess.CalledProcessError):
                await w.qa(self.j, self.c, self.state)
            await w.qa(self.j, self.c, self.state)
            agent.assert_called_once()
            self.assertEqual(
                [c.args[0][0][0] for c in checks.call_args_list],
                ["setup", "python-tests", "jest", "mobile", "mobile"],
            )

    async def test_already_started(self):
        w.git("switch", "-c", "feature/APP-1")
        self.j.active = AsyncMock(return_value=(3, [issue(1)]))
        await w.start(self.j, self.c, self.state)
        self.j.move.assert_not_called()
        self.assertEqual(w.branch(), "feature/APP-1")

    async def test_qa_ignores_development(self):
        w.git("switch", "-c", "qa/parallel")
        rows = [issue(2, "QA")]
        self.j.active = AsyncMock(return_value=(3, [issue(1), *rows]))
        self.j.assigned.side_effect = lambda stage: rows if stage == "qa" else [issue(1)]
        with patch.object(w, "verify_group") as verify:
            await w.qa(self.j, self.c, self.state)
            verify.assert_awaited_once()
            self.j.assigned.assert_awaited_once_with("qa")

    async def test_busy_tester(self):
        w.git("switch", "-c", "qa/manual")
        self.j.active = AsyncMock(return_value=(3, [issue(2, "QA")]))
        with patch.object(w, "agent") as runner:
            await w.qa(self.j, self.c, self.state)
            runner.assert_not_called()
        self.j.move.assert_not_called()

    async def test_base_branch_rejected_before_jira(self):
        for fn in (w.start, w.qa):
            with self.assertRaisesRegex(RuntimeError, "existing"):
                await fn(self.j, self.c, self.state)
        self.j.move.assert_not_called()

    async def test_generic_branch(self):
        w.git("switch", "-c", "feature/manual")
        rows = [issue(1, "To Do"), issue(2, "To Do")]
        self.j.active = AsyncMock(return_value=(3, rows))
        self.j.assigned.side_effect = [[], rows]
        await w.start(self.j, self.c, self.state)
        self.assertEqual(w.branch_ticket(self.state), "APP-1")
        self.assertEqual(w.branch(), "feature/manual")
        self.j.move.assert_awaited_once_with(["APP-1"], "todo", "dev")

    async def test_atlassian_v2_response(self):
        from ai_eng.jira import children, payload, site_id

        site = "https://sample.atlassian.net"
        response = {"data": {"resources": [{"url": site, "cloudId": "123"}]}}
        self.assertEqual(site_id(payload(response), site), "123")
        self.assertEqual(site_id([{"url": site, "id": "old"}], site), "old")
        with self.assertRaises(RuntimeError):
            site_id("unrecognized", site)
        row = issue(1)
        del row["fields"]["subtasks"]
        row["fields"]["customFields"] = {
            "Sprint": {
                "id": "customfield_10020",
                "value": [{"boardId": 3, "id": 1, "state": "active"}],
            }
        }
        call = AsyncMock(return_value={"issues": [row]})
        jira = Jira(
            {**self.c, "jira_board_id": 3}, call, {"searchJiraIssuesUsingJql": {"view": {}}}
        )
        self.assertEqual(await jira.active(), (1, [row]))
        self.assertEqual(children(row), [])
        self.assertEqual(call.await_args.kwargs["view"], "full")

    async def test_target_status(self):
        self.j = Jira(self.c, AsyncMock())
        self.j.tools = {"transitionJiraIssue": {"targetStatus": {}}}
        self.j.group = AsyncMock(side_effect=[[issue(1)], [issue(1, "QA")]])
        await self.j.move(["APP-1"], "dev", "qa")
        self.j.call.assert_awaited_once_with(
            "transitionJiraIssue", issueIdOrKey="APP-1", targetStatus={"name": "QA"}
        )

    async def test_generic_branch_resumes_parent(self):
        w.git("switch", "-c", "feature/current")
        rows = [issue(2), issue(1, kids=[2]), issue(3, "To Do")]
        self.j.active = AsyncMock(return_value=(3, rows))
        self.j.assigned.return_value = rows[:2]
        await w.start(self.j, self.c, self.state)
        self.assertEqual(w.branch_ticket(self.state), "APP-1")
        self.j.move.assert_not_called()
        self.j.assigned.assert_awaited_once_with("dev")

    async def test_existing_parent_starts_missing_child(self):
        w.git("switch", "-c", "feature/current")
        rows = [issue(1, kids=[2]), issue(2, "To Do"), issue(3, "To Do")]
        self.j.active = AsyncMock(return_value=(3, rows))
        self.j.assigned.side_effect = [rows[:1], rows[1:]]
        await w.start(self.j, self.c, self.state)
        self.j.move.assert_awaited_once_with(["APP-1", "APP-2"], "todo", "dev")

    async def test_ambiguous_active_work(self):
        w.git("switch", "-c", "feature/current")
        rows = [issue(1), issue(2)]
        self.j.active = AsyncMock(return_value=(3, rows))
        self.j.assigned.return_value = rows
        with self.assertRaisesRegex(RuntimeError, "matching branch"):
            await w.start(self.j, self.c, self.state)
        self.j.move.assert_not_called()
