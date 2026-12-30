"""Project-specific test selection; existing Make targets are the execution contract."""

import json
import sys


def choose(root, profile, interactive=None):
    interactive = sys.stdin.isatty() if interactive is None else interactive
    packages = ""
    for path in (
        root / "package.json",
        root / "frontend/package.json",
        root / "src/frontend/package.json",
    ):
        if path.exists():
            packages += path.read_text()
    mobile = "react-native" in packages or profile == "python-react-native"
    defaults = {
        "frontend": "react-native" if mobile else "react" if '"react"' in packages else "none",
        "backend": "python" if (root / "pyproject.toml").exists() or mobile else "custom",
        "integration": "maestro"
        if mobile or (root / ".maestro").exists()
        else "selenium"
        if '"react"' in packages
        else "custom",
        "frontend_tests": "jest" if mobile else "vitest" if '"react"' in packages else "none",
        "backend_tests": "pytest",
        "database": "none",
    }
    if interactive:
        for key, default in defaults.items():
            defaults[key] = input(f"{key} framework [{default}]: ").strip() or default
    return defaults


def context(c):
    return (
        "Project testing configuration: "
        + json.dumps(c.get("testing", {}))
        + "\nQA gates are the configured suites below and functional acceptance criteria. "
        "Formatting is the developer's responsibility. Do not run formatters or make check "
        "from ticket instructions. Never block QA or file defects for formatting. "
        "Run the configured tests and build instead. Report actual test or build failures."
        + "\nTest and build commands: "
        + json.dumps(c.get("checks", []))
        + "\nRequired QA commands: "
        + json.dumps(c["qa_checks"])
        + "\nReuse existing test conventions. For Maestro write and execute YAML flows; for Selenium, Playwright, Cypress, Appium or Detox use the selected tool. Exercise the actual running application interactively, capture evidence and report BLOCKED if unavailable. Use only isolated test databases and accounts; never production. Include reproducible steps, expected and actual results for confirmed defects."
    )
