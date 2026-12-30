# Exploratory and device checks

Use a dedicated Jira Test or Test Case, or a leaf Task labelled `exploratory-test`.
During sprint planning the product owner or agile lead creates the ticket in To Do.
Link it to each required development Story or Bug using **is blocked by**. For example,
APP-42 (Story) blocks APP-80 (Test). A mention in the description or a Relates link is insufficient.

When all prerequisites reach QA or Done, the tester takes the test ticket and moves it to
In Progress. Run on a build containing the changes. The command processes assigned In Progress
test tickets in active-sprint rank order. It checks linked work before testing and again
before Jira updates. Missing links or unfinished dependencies leave the test open.
Only the test moves to Done. The framework does not prevent manual Jira transitions.
Stories, epics, bugs and parents with children are excluded. Do not label normal
development subtasks. Override test type names with top-level `explore_types` if needed.
Use `{ticket}` in an adapter argument to select the corresponding test journey.

Run `make explore` from an initialized application with a Git commit. If the project
already uses that name, run `make ai-explore`. After upgrading, rerun `uv run ai-eng init`
to add the new targets to an older generated Make include. Finish any old pending
QA work before upgrading. Older versions can leave tickets In Progress.

Codex runs one temporary probe session per ticket for areas without adapters, except physical hardware.
It receives the ticket requirements and project path. Use isolated builds and disposable accounts.
The command never asks you to type a verdict. It checks for a matching command marker and output
for each agent verdict. This checks execution, but cannot independently establish that a probe
covered every requirement. Inspect the report before relying on the results.

| Area | Suggested exercise |
| --- | --- |
| exploratory | Double-submit, cancel and resume the journey. Look for duplicate or lost data. |
| visual | Change text size, orientation and keyboard state. Check readability and reachable actions. |
| accessibility | Use VoiceOver, TalkBack or keyboard navigation. Verify focus and errors. |
| compatibility | Repeat the journey on two distinct device or browser configurations. |
| offline | Simulate interruption in a test app or isolated proxy. Retry and check persistence. |
| physical | Use a real authorized phone or tablet. Test touch, permissions and resume. |

## Running the checks

Run `make explore` with the project environment ready. To run the existing integration
commands before the agent, set `explore_use_qa_checks = true` at the top of
`.ai-engineering/config.toml` before any tables. Only enable this for trusted, isolated
`qa_checks` commands. A baseline error blocks that ticket. A successful baseline
alone cannot pass any area. For example, a restart test does not verify screen reader focus.

The agent has 15 minutes to execute probes. Missing simulator controls, unavailable
assistive technology and untested recovery paths stay blocked. Supply a physical
adapter for authorized hardware. **A confirmed failure can create a real Jira bug.**

## Simulator-only scope

For projects without physical hardware or screen-reader requirements, set these top-level options
before any tables and align the Jira acceptance criteria.

```toml
explore_physical = false
explore_screen_reader = false
```

Both default to true. Disabling physical checks leaves five required areas. Screen-reader
exclusion retains accessible labels, focus order, keyboard navigation, contrast and errors.
Omitted checks do not count as passes.

## Simulator evidence

Enable a trusted project runner at the top of the project configuration, before any tables.

```toml
explore_devices = [".venv/bin/python", "scripts/explore_mobile.py", "{output}"]
```

The project supplies the script and the application-specific selectors. The framework creates
a private, empty directory per run under `.ai-engineering/reports/` and substitutes its path
for `{output}`. The optional `{ticket}` argument selects a journey. The runner has 20 minutes.
For each disposable simulator create a subdirectory with PNG screenshots and a
`result.json` file like this one.

```json
{"device":"small phone","runtime":"iOS 26","observed":"After disconnect and retry the same record reopened once."}
```

Use only synthetic data. **The selected screenshots and observations are sent to Codex**.
Never capture sign-in screens, secrets or personal data. Ignore reports in Git.
Capture the keyboard, error state and rotated view. Run the same steps on a second
device with different text settings. Interrupt a request at the disposable test server
and check persisted records after retry. The runner must exit nonzero on incomplete
execution. Missing device evidence blocks visual, compatibility and offline results.
Codex can analyse these images, but they cannot establish screen reader behaviour.
A real device requires a separate authorized physical adapter.

## Reading the result

| Observation | Jira result | Command result |
| --- | --- | --- |
| All required areas pass | Test moves to Done | Success |
| Confirmed failure, all checks completed and bugs filed | Test moves to Done. Bugs remain open in the sprint. | Nonzero so failures remain visible |
| Missing device, missing evidence or runner error | Test stays In Progress. Confirmed failures can still be filed. | Nonzero |
| No eligible tickets | No changes | Informational message, no tests executed |

The terminal shows the evidence and ticket links. Keep the local JSON report for your records. Jira receives each failure description, including its supplied evidence. If issue linking is unavailable, the bug description includes the source ticket URL. A test being Done means the investigation finished. Check the report before making a release decision.

## Optional automation

Add one command array per automated area in `.ai-engineering/config.toml`. Supply your own
test adapters, for example a wrapper around a Playwright or Maestro suite. The framework
runs each configured adapter from the project root with a 15-minute timeout.

```toml
[explore]
compatibility = ["python", "scripts/check_browsers.py"]
```

Return exit code zero and one JSON object on stdout for an executed check, including a
failed assertion. A nonzero exit indicates a runner problem. Example adapter output:

```json
{"status":"PASS","targets":["Safari iOS 18","Chrome Android 15"],"evidence":"Draft survived reload on both. Report run-42."}
```

Use PASS or FAIL. Physical checks also require `"physical": true`. The adapter or tester
must verify the actual hardware. The CLI cannot infer that from a target name.
When hardware testing is required, a missing physical adapter leaves it BLOCKED.
A missing verdict, evidence or required device also blocks a pass.

Reports are saved under `.ai-engineering/reports/explore-<ticket>-*.json`. Add that directory
to your application's Git ignore rules. Inspect `areas` for the target, verdict and evidence.
For a blocked area, read `reason` and any `partial_evidence` before retrying. The command does
not commit or merge. Run only trusted adapters on isolated test systems.

## Example ticket

**Recover a draft after an interrupted save**

Use two simulator models and a disposable account. Cancel an edit, interrupt the next
save after the server commits, then reconnect and retry. Relaunch and confirm exactly
one draft exists. Check the error label, keyboard navigation, enlarged text and rotated
layout. Capture the expected and observed outcome for each target.

If the retry creates two drafts, record a reproducible failure and verify the linked
bug in the sprint. If the second simulator cannot boot, compatibility stays blocked.
Fix the environment and rerun `make explore` while the test remains In Progress.
