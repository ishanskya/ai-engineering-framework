# AI Engineering Framework

A Python CLI that connects **Codex**, **Jira via MCP** and **local Git**. It takes a developer from an assigned sprint issue to a reviewed commit, then hands verification to a separate QA workflow. A human approves the feature diff before it reaches the local integration branch.

Designed for **React or React Native frontends with Python backends**. Other stacks can supply their own build, test, formatting and integration commands. The coordinator still requires Python 3.11+, Git and Make on Linux or macOS.

[Quick start](#quick-start) · [Workflow guide and command reference](docs/workflow.md) · [Configuration examples](docs/configuration.md) · [Contributing](CONTRIBUTING.md) · [Security](SECURITY.md)

## What happens during delivery?

| Phase | Responsibility | Evidence |
| --- | --- | --- |
| Pick up | Python selects an eligible Jira group using assignment, status, sprint and rank. | Story and children move together, with a local record for retries. |
| Develop | Codex reads the application's AGENTS.md, implements the scope and runs focused unit tests. | Unstaged changes, test results and configured formatting checks. |
| Review | One static review can repair in-scope defects. | Git tree snapshot for the final diff. |
| Approve | A human confirms the snapshot in a terminal. | Local commit, fast-forward and Jira handoff to QA. |
| Explore | Run `make explore` for assigned In Progress test tickets. | [Exploration report](docs/explore.md), linked bugs and test completion. |
| Verify | Tickets stay in QA while the tester adds or repairs tests and runs the configured suites. Passing groups move directly to Done. | Only allowlisted regular test files can reach automatic delivery. |
| Audit | A separate security review runs on the clean base branch. | Findings and Jira backlog links, including any incomplete filing. |

No Git hosting provider is required. The CLI never pushes changes or creates a pull request. Branch creation stays with the developer or tester.

## Independent development and testing

A linked prerequisite in the configured QA status or Done is ready for development.
Unfinished feature blockers and missing interfaces still stop development. Exploratory
test assignments do not reserve the developer's slot. QA selects stories and bugs in QA,
while exploration selects dedicated In Progress test tickets linked to delivered stories or bugs. Neither waits for unrelated work.
[See the sprint planning example](docs/workflow.md#exploratory-and-device-checks).
To run these workflows concurrently, use separate Git worktrees. Integrate changes against
the current base branch and refresh stale work before delivery.

## Which test command should I run?

| | `make qa` (also `make QA`) | [`make explore`](docs/explore.md) |
| --- | --- | --- |
| Use it for | Automated regression and acceptance testing of merged changes | Investigating how a user journey behaves across devices and unexpected conditions |
| Jira scope | One assigned Story or Bug and its subtasks in QA | All assigned In Progress test tickets in the active sprint |
| How it runs | Codex writes or repairs tests. The coordinator runs the configured test, build and integration commands. | Codex runs isolated probes. Project adapters can handle specific areas, including authorized hardware. |
| Git | Start on a clean `qa/` branch at the base tip. Passing test-only edits may merge automatically. | No special branch required. No framework commit or merge. |
| Completion | QA → Done after successful verification. Failed checks keep the group in QA. | In Progress → Done after all required checks have evidence and confirmed failures have Jira bugs. Blocked checks leave the test open. |

**What does exploration cover?** Unexpected actions and recovery, visual design and usability, accessibility, cross-device compatibility, interrupted connectivity and physical hardware. Unavailable devices and unverified journeys stay blocked. No terminal verdict is required. [See the example session, evidence requirements and automation setup](docs/explore.md).

### Run an exploratory test

1. In the active Jira sprint, assign yourself a Test or Test Case, or a standalone task labelled `exploratory-test`. Link the test using **is blocked by** to each development Story or Bug. When all reach QA or Done, move the test to **In Progress**. Describe the journey, expected result and any allowed gaps.
2. Prepare an isolated build with disposable data. Configure [device evidence and required checks](docs/explore.md#simulator-only-scope) before starting. The project supplies the simulator runner. Screenshots from that runner are sent to Codex.
3. From the initialized application root, run the following command.

```sh
make explore
```

The command processes **all** eligible tickets without prompting for verdicts. A **PASS** records verified behaviour. A **FAIL** can file a linked sprint bug. **BLOCKED** means evidence is missing and keeps the ticket open. Inspect `.ai-engineering/reports/explore-*.json` for the per-area results and any partial evidence. [Read the full guide](docs/explore.md) for examples and exit codes.

## Quick start

Install [uv](https://docs.astral.sh/uv/), [Codex CLI](https://developers.openai.com/codex/cli/) and a Jira MCP bridge compatible with your Atlassian site. The examples use `mcp-remote` on PATH. You need an application repository with a local `develop` branch and permission to work on the target Jira board.

**1. Build the distribution** from this repository.

```sh
make setup
make check
make build
```

**2. Install the wheel** in your application. Use a versioned path inside the application or an internal package registry for a portable lockfile. This example assumes adjacent checkouts and a uv-managed application.

```sh
cd ../my-application
mkdir -p tools/wheels
cp ../ai-engineering-framework/dist/ai_engineering_framework-0.4.13-py3-none-any.whl tools/wheels/
uv add --dev ./tools/wheels/ai_engineering_framework-0.4.13-py3-none-any.whl
uv run ai-eng init
```

**3. Configure the application.** Edit `.ai-engineering/config.toml` using the [configuration guide](docs/configuration.md). Set the site, board, sprint field, statuses, test paths and commands. Add root `AGENTS.md` with the project's conventions. Keep credentials outside committed files.

```sh
make ai-auth
make ai-doctor
make ai-status
```

Review and integrate the setup files into your base branch before starting feature work. Use a disposable Jira project and a test application for the first run. Commands such as `make start` make real changes to Jira.

**4. Start one ticket** from a clean local base branch.

```sh
git switch -c feature/next-change develop
make start
make develop
make review
```

Inspect the complete change. Only then run `make approve`. See the [workflow guide](docs/workflow.md) for QA, security, retries and the copyable command list.

## Architecture and scope

- [CLI](src/ai_eng/cli.py) handles configuration, locking and failure reports.
- [Jira adapter](src/ai_eng/jira.py) uses an authenticated MCP session for issue selection, transitions and bug reporting.
- [Workflow coordinator](src/ai_eng/workflow.py) runs agents and checks Git snapshots before delivery.
- [Project setup](src/ai_eng/project.py) isolates runtime data and generates Make targets. [Test selection](src/ai_eng/testing.py) suggests tools based on the application.

This is a local workflow for trusted repositories. It does not replace server-enforced branch protection, isolated CI runners or an independent security assessment. QA executes project code and can automatically commit allowed test changes. Read [the trust model](SECURITY.md) before enabling it. CI checks use disposable repositories and simulated external services. Live Jira, Codex and device compatibility must be verified in each deployment.


## How this fits a team

For a Python API with a React client, keep your existing browser suite and call it through
`qa_checks`. The [Full Stack FastAPI Template](https://github.com/fastapi/full-stack-fastapi-template)
uses Playwright and GitHub Actions. A project using this framework can invoke Playwright from
a configured command and still require an independent CI run before release.

For React Native, a local Maestro journey provides quick feedback. Teams can use
[Expo's Maestro reporting](https://docs.expo.dev/eas-insights/maestro/) to follow failures
across builds. This CLI prints local results and does not upload artifacts to Expo.
