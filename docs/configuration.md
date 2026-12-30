# Application configuration

[Home](../README.md) · [Commands and retries](workflow.md)

Run `uv run ai-eng init` from the application root. The wizard suggests a stack based on
`package.json` and `pyproject.toml`. For repeatable setup use `--non-interactive` and edit
the generated files. The React Native profile is also available through
`--profile python-react-native`. Install Ruff in your Python environment and Prettier in
the frontend, or change the generated formatting rules to use your tools.

## Jira and Codex

Edit the existing keys in `.ai-engineering/config.toml`. The values below are examples.
Keep the generated tables and avoid defining a key twice.

```toml
base = "develop"
project = "APP"
jira_url = "https://your-site.atlassian.net"
jira_board_id = 12
sprint_field = "customfield_10020"
acceptance_fields = []
jira_mcp = ["mcp-remote", "https://mcp.atlassian.com/v2/mcp"]
```

Set the sprint field to your site's actual custom field. Map the four entries under
`[statuses]` to your exact To Do, In Progress, QA and Done names. The project needs
one active sprint on the configured board. The bridge must support site discovery,
paginated Jira search, transitions and bug creation. Validate the tool schema and Jira
permissions with a non-production board before enabling writes. Your user needs to
own the parent and all children. Current selection expects Jira types Story or Bug.

`make ai-auth` signs into the project-local Codex environment. `make ai-doctor` contacts
the Jira bridge and checks the configured sprint. Register additional interactive
Codex connections separately with `make ai-mcp-setup`. Do not paste tokens into TOML.

## React and Python

Example top-level values for an application with a Python environment, a React app
under frontend and Selenium tests under tests/selenium. Install browser dependencies
and start isolated services through your own setup command or test fixtures.

```toml
qa_setup = [["make", "setup"]]
checks = [["uv", "run", "pytest", "tests/unit"], ["npm", "--prefix", "frontend", "run", "test:ci"]]
qa_checks = [["uv", "run", "pytest", "tests/selenium"]]
test_paths = ['tests/selenium/test_[a-zA-Z0-9_]+\.py', 'tests/unit/test_[a-zA-Z0-9_]+\.py']
```

## React Native and Python

For Expo or React Native, install Maestro and prepare a disposable simulator or emulator
with a test build and isolated API. The following example assumes a project-owned
`prepare-device` target that also cleans up stale state and a noninteractive Jest script.

```toml
qa_setup = [["make", "prepare-device"]]
checks = [["uv", "run", "pytest"], ["npm", "--prefix", "frontend", "run", "test:ci"]]
qa_checks = [["maestro", "test", ".maestro"]]
test_paths = ['\.maestro/[a-zA-Z0-9_-]+\.yaml', 'tests/test_[a-zA-Z0-9_]+\.py']
```

The framework does not provision devices. To run a ticket-specific harness instead, put
`{ticket}` in a QA command argument. The coordinator substitutes the parent issue key.

## Other stacks

Set the wizard choices to match your tools. Supply explicit argument arrays, for example
`[["npm", "run", "test:ci"]]`. Commands run from the application root, without a shell.
Keep checks noninteractive and return a nonzero exit on failure. Configure narrow
`test_paths` expressions for permitted files. Provide project instructions in AGENTS.md.

Use `make -n ai-check` to preview the launcher. Run the underlying commands locally
before your first QA handoff. An exit code alone does not prove that a test ran.
Have the project runner reject empty or skipped suites and retain test reports.
