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
        "Do not run the configured suites or build. The coordinator executes them once and saves progress."
        + "\nTest and build commands: "
        + json.dumps(c.get("checks", []))
        + "\nRequired QA commands: "
        + json.dumps(c["qa_checks"])
        + "\nReuse existing test conventions. Write Maestro YAML or tests for the selected framework. Return PASS when test preparation is complete. Runtime evidence belongs to the coordinator. Do not run simulators or retry infrastructure. Use only isolated test databases and accounts; never production. Include reproducible steps, expected and actual results for confirmed defects."
    )
