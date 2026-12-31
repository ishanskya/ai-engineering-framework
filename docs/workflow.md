# Workflow and command reference

[Project home](../README.md) · [Configuration](configuration.md) · [Command list](#copyable-command-list)

> **Where to run commands**
> Use the root of the application where you installed the framework. The framework source directory has its own Makefile for maintaining this package. Examples assume a local base branch named `develop`. No command creates or deletes branches, pushes to GitHub, opens a pull request or merges into `main`.

## Setup

Follow [the quick start](../README.md#quick-start) to install the wheel and initialize the application. Then use [the configuration examples](configuration.md) to set up your project. A project-owned command wins when its name conflicts with a framework alias.

**Upgrading** — Finish pending deliveries first. Initialization preserves existing configuration and generated Make targets. Generate a fresh example in a disposable project, compare it with your existing files, and reconcile missing commands and settings. Update the dependency and lockfile together.

### Configure testing and formatting

| Setting | Purpose |
| --- | --- |
| `checks` | Test and build commands run by QA and `make ai-check`. Keep formatting out of this list. |
| `qa_setup` | Prepare isolated dependencies, accounts and test data. |
| `qa_checks` | Mandatory integration journeys. Use `{ticket}` in arguments for the parent issue key. |
| `test_paths` | Full-path patterns allowed for automatic QA delivery. Keep application code outside these paths. |
| `secret_check` | Scan staged changes before delivery. |
| `security_checks` | Optional standalone scanners. Never point them back at `make security`. |
| `formatters` and `format_checks` | Write and verify matching changed files. Configure both for each language. |

Example for Python projects with Ruff on the command path. Add equivalent rules for other languages. The framework appends matching relative paths to each command.

```toml
[formatters]
'.*\.pyi?' = ["ruff", "format", "--"]

[format_checks]
'.*\.pyi?' = ["ruff", "format", "--check", "--"]
```

## Daily workflow

Create a fresh branch yourself. A neutral name lets Jira rank determine the next issue. If you know the ticket, use a name such as `feature/APP-123` or `bugfix/APP-456`.

```sh
git switch develop
git switch -c feature/next-change
make start
make develop
make review
```

**Pause here.** Inspect the final changes, including untracked files. Run `make approve` separately only when satisfied. Read the exact diff and type `APPROVE` yourself to authorize local delivery.

| Command | What happens | Side effects |
| --- | --- | --- |
| `make start` | Resumes assigned In Progress work or picks the first eligible assigned To Do Story or Bug by active-sprint rank. Checks the subtasks and moves children before the parent. | Can change Jira and save a local assignment. |
| `make develop` | Requires a clean matching branch and one assigned In Progress Story or Bug in the active sprint. Uses Codex to read root AGENTS.md, plan, implement and run focused unit tests. Applies configured formatting and checks it. | Edits files and leaves them unstaged. |
| `make format` | Applies configured formatters and verifies the result. | Edits matching changed files. |
| `make format-check` | Verifies matching changed files. | No formatting edits. |
| `make review` | Performs one static review against the Jira group and fixes confirmed application defects. Defers test execution and simulator evidence to QA. | May edit source. Saves the reviewed snapshot on success. |
| `make approve` | Checks the snapshot and formatting, shows the diff and asks for human confirmation. Commits, fast-forwards local develop and moves the reviewed group to QA. | Changes Git and Jira. Stops on develop. |

You can implement the change interactively in Codex Desktop instead of running `make develop`. Follow AGENTS.md, cover the issue and subtasks, run focused unit tests, then use `make format` and `make format-check`. Leave files unstaged for review.

## QA and security

### QA

Development, QA and exploration can proceed independently. Use separate Git worktrees for simultaneous commands, with dependencies and local tools configured in each. One workflow at a time can use a checkout. Each workflow retains its own retry state. If develop advances during verification, refresh the tester branch and verify again before delivery. Choose a unique branch name on each new run. Reuse the original branch for a retry.

```sh
git switch develop
git switch -c qa/sprint-01-checks
make QA
```

QA picks **one eligible assigned group** from the active sprint's QA column. The parent and subtasks remain in QA while tests run. Successful verification moves subtasks first and then the parent directly to Done. Jira must allow QA → Done. If the final transition is interrupted, retry on the same branch to finish the remaining transitions. Examples include Maestro on an isolated mobile simulator or Selenium for a web application. Use disposable accounts and data.

- Passing, allowed test changes can be committed and delivered to local develop automatically. The verified ticket group moves to Done.
- A failed check or missing evidence stops completion. Confirmed product defects are reported to the active sprint. Inspect the output before retrying.
- Formatting belongs to development. QA does not require a separate formatting pass.
- `make qa` and `make QA` invoke the same workflow. To run existing tests without Jira delivery, use your application's test targets.

### Resume interrupted QA

Run the same command on the original tester branch. After the agent prepares the tests, the
coordinator saves each successful command. An unchanged retry skips setup, agent preparation
and completed commands. Changed code, acceptance details or configuration require fresh evidence.
A failed command is the retry unit. Separate Python, Jest and build commands to avoid repeating
unrelated suites. A single command that runs a whole suite retries that suite.

For independent Maestro journeys, supply a trusted adapter that runs one file at a time.
Place these settings before any TOML tables.

\`\`\`toml
qa_flow_glob = "tests/mobile/*.y*ml"
qa_checks = [[".venv/bin/python", "scripts/qa_mobile.py", "{ticket}", "--flow", "{flow}"]]
qa_retry_driver_errors = true
\`\`\`

Only opt in if the adapter reserves exit 75 exclusively for confirmed transient driver errors.
The coordinator makes three attempts total per affected flow without invoking Codex again.
After three driver errors, the flow remains unverified and the report records PASS WITH WARNINGS.
This permits delivery and Jira completion when all other checks pass. Assertions and other
failures stop delivery. Review the final terminal summary and the report in the Git common
directory under \`ai-engineering/qa-<ticket>-report.json\`. Neither contains raw driver logs.

### Exploratory and device checks

During planning, the product owner or agile lead adds a separate test ticket in To Do.
The tester takes ownership once every development dependency has reached QA or Done.

| Example | Jira state | Who can proceed |
| --- | --- | --- |
| APP-42 implements a feature | In Progress | The developer can continue. APP-80 waits. |
| APP-42 blocks APP-80 and the feature is delivered | QA | QA can verify APP-42. The tester can move APP-80 to In Progress. The developer can start dependent work. |
| APP-80 is the exploratory test | In Progress | Its assignee runs `make explore`. Ordinary QA still selects APP-42 independently. |
| APP-80 has complete evidence and all confirmed bugs are filed | Done | APP-42 keeps its own status. |

Set the link from APP-80 using **is blocked by APP-42**. Keep both issues in the same project.
The command verifies Jira status, so the tester must still select a build containing the change.
If a prerequisite reopens, resolve it and rerun exploration.

Run [`make explore`](explore.md) independently for up to six agent or adapter-driven checks covering exploratory behaviour, visual usability, accessibility, compatibility, offline recovery and physical hardware. It records evidence, files linked sprint bugs and closes completed test tickets.

### Security

Run `make security` separately on a clean `develop` branch. The default reviewer has read-only code access. Confirmed issues create High-priority Jira backlog bugs outside the sprint. The final report pairs findings with created or existing tickets and flags unconfirmed filing. Findings can produce a nonzero exit even when Jira filing succeeds.

## Troubleshooting

| Symptom | Next step |
| --- | --- |
| Missing command | Run `make -n TARGET` to preview a target. Check generated aliases and your Makefile include. |
| Jira unavailable | Run `make ai-doctor`. Check the bridge, OAuth, permissions, board and sprint field. |
| No eligible issue | Check assignment, status, rank and sprint membership for the parent and every subtask. |
| Development refuses to start | Check `git status -sb`, the matching branch, active blockers and the number of assigned stories or bugs. |
| Formatting fails | Run `make format`, then `make format-check`. Review any changed files again. |
| Missing or stale review | Run `make review` in the same checkout. Wait for “Awaiting human review” before approval. |
| Approval interrupted | Read the final report and run `make ai-status`. If delivery is pending, fix the reported cause and resume with `make approve`. |
| QA interrupted | Stay on the same QA branch, fix the reported blocker and rerun `make QA`. Avoid concurrent deliveries. |
| Develop advanced | Reconcile the changes manually. Review the updated feature before delivery. |

## Maintaining the framework

From the framework source folder, `make test` runs the framework's unittest suite, `make lint` runs Ruff checks and `make format` formats the framework itself. Offline tests use temporary repositories and simulated services. They do not establish live OAuth, device or Jira delivery success.

Codex handles development. Optional review, QA and security adapters under `[agents]` accept the prompt on standard input and return one JSON object with `verdict` (PASS, BLOCKED or FAIL), a nonempty `summary` and a `defects` list of redacted strings. Use trusted commands and isolated test environments. Approval is enforced by the delivery command, not by a global Git hook.

## Application-specific commands

Applications own their runtime and test targets. Examples include `make dev`, `make api`,
`make ui`, `make test`, `make build` and `make integration`. Inspect the application's Makefile.
Initialization does not implement those commands. The framework supplies aliases such as
`make ai-check` when an application defines its own `make check`. Capitalized `make QA` and
lowercase `make qa` select the same framework workflow unless overridden.

## Copyable command list

Copy this block into your notes. **Run one command at a time per checkout.** Some commands change Jira, edit files or commit and merge changes. The names below are available after initialization. The framework also exposes an ai- prefixed version of each short command.

```sh
# Setup and diagnostics
make ai-init           # Initialize the framework after installation
make ai-auth           # Sign in to Codex
make ai-mcp-setup      # Configure Codex MCP integration
make ai-mcp-list       # List Codex MCP connections
make ai-doctor         # Check Jira access and active sprint
make ai-status         # Show branch and workflow records
make ai-codex          # Open Codex in the project environment

# Development on a manually created feature/ or bugfix/ branch
make start             # Resume or pick up assigned Jira work
make develop           # Implement, unit test and format with Codex
make format            # Format and verify changed files
make format-check      # Verify formatting without editing
make review            # Static review and targeted fixes
make approve           # Human approval, commit, merge and move to QA

# Separate workflows
make explore           # Run probes for assigned In Progress test tickets
make QA                # Test and deliver on a fresh qa/ branch
make security          # Security report and Jira bugs on clean develop
make ai-check          # Run configured framework checks

# If an application already defines a target, use its framework alias.
# Example: make ai-review instead of make review
```
