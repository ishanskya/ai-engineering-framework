# Exploratory and device checks

Use a dedicated Jira Test or Test Case, or a leaf Task labelled `exploratory-test`.
Assign it to yourself, add it to the active sprint and move it to In Progress.
The command processes all matching assigned In Progress tickets in rank order.
Stories, epics, bugs and parents with children are excluded. Do not label normal
development subtasks. Override test type names with top-level `explore_types` if needed.
Use `{ticket}` in an adapter argument to select the corresponding test journey.

Run `make explore` from an initialized application with a Git commit. If the project
already uses that name, run `make ai-explore`. After upgrading, rerun `uv run ai-eng init`
to add the new targets to an older generated Make include. Finish any old pending
QA work before upgrading. Older versions can leave tickets In Progress.

Use a disposable account and an isolated test build. Choose a journey, such as
saving a draft and reopening it. For each area the terminal asks for a verdict,
target names and observations. Record the expected and observed result and a
sanitized evidence reference. Press Enter to mark a check blocked. Do not include
customer data, passwords or hardware serial numbers.

| Area | Suggested exercise |
| --- | --- |
| exploratory | Double-submit, cancel and resume the journey. Look for duplicate or lost data. |
| visual | Change text size, orientation and keyboard state. Check readability and reachable actions. |
| accessibility | Use VoiceOver, TalkBack or keyboard navigation. Verify focus and errors. |
| compatibility | Repeat the journey on two distinct device or browser configurations. |
| offline | Simulate interruption in a test app or isolated proxy. Retry and check persistence. |
| physical | Use a real authorized phone or tablet. Test touch, permissions and resume. |

## Example session

Start the application separately on the devices you plan to test. From the application root run `make explore`. The command shows the Jira ticket and then prompts for each unconfigured area. For example, after trying to save an offline draft:

```text
PASS, FAIL or Enter to mark blocked: FAIL
Device/OS or browser versions (comma separated): iPhone 15 iOS 18
Journey, expected result, observation and evidence reference: Saved a draft offline and retried once. Expected one record. Found two. See run 42.
```

Use your actual results. **FAIL can create a real Jira bug.** Press Enter if you cannot run a check. A simulator does not count as a physical device. For compatibility, enter two or more distinct targets separated by commas.

## Reading the result

| Observation | Jira result | Command result |
| --- | --- | --- |
| All six areas pass | Test moves to Done | Success |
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
Unconfigured checks use terminal prompts or become BLOCKED without an interactive terminal.
A missing verdict, evidence or required device also blocks a pass.

Reports are saved under `.ai-engineering/reports/explore-<ticket>-*.json`. The command returns
nonzero for any failure or blockage. Confirmed FAIL results create or reuse linked bugs in the active sprint. The command
prints Jira links and moves the test to Done when all six areas have evidence and
filing succeeds. A failed check still returns a nonzero exit even after completion.
BLOCKED results and unconfirmed filing leave the test open. No Git delivery occurs.
Run only trusted adapters. The tool does not alter host network settings or provision devices.
