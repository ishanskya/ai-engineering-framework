# Contributing

Use Python 3.11 or later, Git, Make and uv on Linux or macOS. From this repository:

```sh
make setup
make check
make build
```

Keep changes focused and add a regression test. Use temporary Git repositories and
fake Jira responses for automated tests. Never require a live account in CI. Exercise
fresh installation and repeat initialization when changing the installer. Check
existing Make targets, generated files and project-local credential exclusions.

For a release, check the version in pyproject.toml, update the wheel example, test
both distributions from a clean environment and document any migration steps.
Wait for CI on supported platforms. Review the staged file list and private data
before any publication. No licence has been selected yet.
