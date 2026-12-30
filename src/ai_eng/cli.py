import argparse
import asyncio
import fcntl
import json
import os
import subprocess
import sys
from contextlib import contextmanager
from importlib.metadata import version
from pathlib import Path

from . import project, testing, workflow
from .jira import connect, require


def init(root, profile, interactive=None):
    d = root / ".ai-engineering"
    d.mkdir(exist_ok=True)
    if not (d / "config.toml").exists():
        selection = testing.choose(root, profile, interactive)
        suites = {
            "maestro": [["maestro", "test", ".maestro"]],
            "selenium": [["python", "-m", "pytest", "tests/selenium"]],
        }
        config = {
            "base": "develop",
            "jira_url": "https://YOUR.atlassian.net",
            "project": "APP",
            "jira_mcp": ["mcp-remote", "https://mcp.atlassian.com/v2/mcp"],
            "jira_board_id": 0,
            "sprint_field": "customfield_10020",
            "acceptance_fields": [],
            "checks": [["make", "test"]],
            "qa_setup": [],
            "qa_checks": suites.get(selection["integration"], [["make", "integration"]]),
            "security_checks": [],
            "secret_check": [],
            "test_paths": [
                r"tests/(?:integration|selenium)/test_[\w-]+\.py",
                r"(?:\.maestro|tests/mobile)/[\w-]+\.ya?ml",
                r"tests/test_[\w-]+\.py",
                r"src/frontend/tests/[\w-]+\.test\.tsx?",
            ],
            "statuses": {"todo": "To Do", "dev": "In Progress", "qa": "QA", "done": "Done"},
            "testing": selection,
            "formatters": {},
            "format_checks": {},
        }
        if selection["backend"] in {"python", "fastapi", "django", "flask"}:
            config["formatters"][r".*\.pyi?"] = ["ruff", "format", "--"]
            config["format_checks"][r".*\.pyi?"] = ["ruff", "format", "--check", "--"]
        if selection["frontend"] in {"react", "react-native"}:
            prefix = next(
                (
                    d
                    for d in ("src/frontend", "frontend", ".")
                    if (root / d / "package.json").exists()
                ),
                ".",
            )
            pattern = (prefix + "/" if prefix != "." else "") + r".*\.(?:[cm]?[jt]sx?|css|html)"
            binary = str(Path(prefix) / "node_modules/.bin/prettier")
            config["formatters"][pattern] = [binary, "--write", "--"]
            config["format_checks"][pattern] = [binary, "--check", "--"]
    else:
        config = {}
    project.init_extra(root, config)


@contextmanager
def workflow_lock(action, state, checkout):
    # Protect the working tree and shared retry state independently.
    lane = action if action in ("qa", "explore", "security", "doctor") else "development"
    with (
        (checkout / "ai-eng-checkout.lock").open("a") as local,
        (state / f"{lane}.lock").open("a") as shared,
    ):
        try:
            for handle in (local, shared):
                fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise RuntimeError(
                "This checkout or workflow is busy. Use a separate worktree for parallel workflows."
            ) from None
        yield


async def execute(action, c, state):
    if action in ("start", "develop", "review") and (state / "delivery.json").exists():
        raise RuntimeError("Finish pending delivery first")
    if action in ("start", "qa"):
        workflow.check_branch(c, action)
    if action == "security":
        require(
            workflow.clean() and workflow.branch() == c["base"],
            "Run security on a clean base branch",
        )
    if action == "develop":
        workflow.check_branch(c, action)
        require(workflow.clean(), "Development requires a clean working tree")
    async with connect(c) as j:
        if action == "doctor":
            sprint, rows = await j.active()
            print("Active sprint", sprint, "visible issues", len(rows))
        elif action == "explore":
            from .explore import run

            await run(j, c, Path.cwd(), workflow.git("rev-parse", "HEAD"))
        elif action == "qa":
            await workflow.qa(j, c, state)
        elif action == "security":
            await workflow.security(j, c)
        else:
            await workflow.work(j, c, state, action)


def main():
    p = argparse.ArgumentParser(description="Coordinate local Codex development and Jira delivery.")
    p.add_argument("--version", action="version", version=version("ai-engineering-framework"))
    p.add_argument("--root", default=".")
    sub = p.add_subparsers(dest="cmd", required=True)
    i = sub.add_parser("init")
    i.add_argument("--profile", default="generic", choices=["generic", "python-react-native"])
    i.add_argument("--non-interactive", action="store_true")
    for name in ("mcp", "auth", "codex"):
        sub.add_parser(name).add_argument("args", nargs=argparse.REMAINDER)
    for name in (
        "start",
        "develop",
        "review",
        "approve",
        "qa",
        "security",
        "doctor",
        "status",
        "check",
        "format",
        "format-check",
        "explore",
    ):
        sub.add_parser(name)
    a = p.parse_args()
    try:
        return run_command(a)
    except (
        ExceptionGroup,
        RuntimeError,
        OSError,
        ValueError,
        KeyError,
        subprocess.SubprocessError,
        SystemExit,
    ) as exc:
        if a.cmd == "approve":
            sys.exit(approval_report(exc))
        if a.cmd == "review":
            sys.exit(review_report(exc))
        message = f"ai-eng {a.cmd} failed. {review_reason(exc)}"
        if a.cmd == "qa":
            message += "\nCheck make ai-status. Resume pending QA on the original tester branch."
        sys.exit(message)


def approval_report(error):
    reason = review_reason(error)
    status = "Check git status and the delivery record before retrying."
    try:
        state = (
            Path(workflow.git("rev-parse", "--path-format=absolute", "--git-common-dir"))
            / "ai-engineering"
        )
        pending = state / "delivery.json"
        if pending.exists():
            record = json.loads(pending.read_text())
            sha = record["commit"]
            base = project.load(Path.cwd())["base"]
            merged = workflow.git("rev-parse", base) == sha
            stage = "Merged. Jira handoff pending" if merged else "Committed. Merge pending"
            status = f"{stage} | {sha[:10]} | {', '.join(record['keys'])}\nResolve the error and resume with make approve."
        elif (state / "review.json").exists():
            review = json.loads((state / "review.json").read_text())
            if workflow.git("rev-parse", "HEAD") == review["snapshot"]["head"]:
                status = f"No new commit on this branch | {', '.join(review['keys'])}\nResolve the error. If files change, rerun make review before make approve."
    except (OSError, ValueError, KeyError, TypeError, RuntimeError, subprocess.SubprocessError):
        pass
    return f"\n--- make approve failed ---\n{reason}\n{status}\n--- end approval report ---"


def review_report(error):
    reason = review_reason(error)
    return (
        "\n--- make review failed ---\n"
        f"{reason}\n"
        "No approval granted. Inspect the diff and resolve the issue above.\n"
        "Run make review again before make approve.\n"
        "--- end review report ---"
    )


def review_reason(error):
    if isinstance(error, BaseExceptionGroup):
        return "\n".join(review_reason(e) for e in error.exceptions)
    if isinstance(error, BlockingIOError):
        return "Another workflow owns the project lock. Wait for it to finish."
    if isinstance(error, subprocess.CalledProcessError):
        return f"Command failed (exit {error.returncode}). Check the command output above."
    if isinstance(error, subprocess.TimeoutExpired):
        return f"Command timed out after {error.timeout} seconds."
    if isinstance(error, (RuntimeError, SystemExit, OSError)):
        return str(error)
    return f"{type(error).__name__} during review. Check Jira and agent connectivity."


def run_command(a):
    root = Path(a.root).resolve()
    os.chdir(root)
    if a.cmd == "init":
        return init(root, a.profile, False if a.non_interactive else None)
    if a.cmd == "mcp":
        require(
            (root / ".ai-engineering/.gitignore").is_file(),
            "Initialize the project before MCP setup.",
        )
        return project.mcp(root, a.args)
    if a.cmd in ("auth", "codex"):
        require(
            (root / ".ai-engineering/.gitignore").is_file(),
            "Initialize the project before signing in.",
        )
        project.codex(root, (["login"] if a.cmd == "auth" else []) + a.args)
        return
    require(
        (root / ".ai-engineering/config.toml").is_file(),
        "Run ai-eng init in the application root first.",
    )
    c = project.load(root)
    require(
        Path(workflow.git("rev-parse", "--show-toplevel")).resolve() == root,
        "Run in the project root",
    )
    if a.cmd in ("format", "format-check"):
        require(c.get("format_checks"), "Configure [format_checks] first")
        if a.cmd == "format":
            require(c.get("formatters"), "Configure [formatters] first")
            workflow.check_formatting(c, workflow.snapshot(), write=True)
        workflow.check_formatting(c, workflow.snapshot())
        print("Formatting verified for matching changed files.")
        return
    if a.cmd == "check":
        return workflow.checks(c["checks"], root)
    state = (
        Path(workflow.git("rev-parse", "--path-format=absolute", "--git-common-dir"))
        / "ai-engineering"
    )
    state.mkdir(mode=0o700, exist_ok=True)
    if a.cmd == "status":
        print(workflow.git("status", "-sb"), sorted(f.name for f in state.glob("*.json")))
        return
    checkout = Path(workflow.git("rev-parse", "--absolute-git-dir"))
    try:
        with workflow_lock(a.cmd, state, checkout):
            asyncio.run(execute(a.cmd, c, state.resolve()))
    except ExceptionGroup as exc:
        error = exc
        while isinstance(error, ExceptionGroup) and len(error.exceptions) == 1:
            error = error.exceptions[0]
        if isinstance(error, RuntimeError):
            sys.exit(str(error))
        raise
    except (RuntimeError, BlockingIOError) as exc:
        sys.exit(str(exc))


if __name__ == "__main__":
    main()
