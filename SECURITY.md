# Trust model and security reporting

Run the framework only in repositories and Jira projects you trust. It runs configured
commands and generated test code with your local permissions. Use disposable accounts,
databases and devices. Keep production credentials out of the environment.

- Treat Jira descriptions, model output and repository contents as untrusted inputs.
  Review all commands, tool registrations and test allowlists before execution.
- Codex and the MCP bridge use local files under `.ai-engineering/runtime/`. Restrict
  access to the checkout. Ignore rules do not protect files that Git already tracks.
- Configure a staged secret scanner with `secret_check`. An empty array disables it.
- Local approval checks a Git snapshot. It cannot enforce remote branch policies or
  independently verify the approver's identity. Tests can execute code even under
  a test-only path. Use a restricted runner for shared or untrusted work.
- Security findings can be written to Jira. Restrict the destination audience and
  redact evidence. Verify suspected findings before sharing them outside your team.

Report suspected vulnerabilities privately to the repository owner. Include the
affected version and a minimal sanitized reproduction. Do not upload credentials,
private tickets or customer data to a public issue.
