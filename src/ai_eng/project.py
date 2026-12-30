"""Project-local configuration and Codex command gateway."""

import json
import os
import re
import shutil
import subprocess
import tomllib
from pathlib import Path

SERVERS = {
    "atlassian": "https://mcp.atlassian.com/v2/mcp",
    "openai-docs": "https://developers.openai.com/mcp",
}


def write_new(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    if not path.exists():
        path.write_text(text, encoding="utf-8")


def config_text(c):
    lines = []
    for key, value in c.items():
        if not isinstance(value, dict):
            lines.append(f"{key} = {json.dumps(value)}")
    for key, value in c.items():
        if isinstance(value, dict):
            lines.append(f"\n[{key}]")
            lines.extend(f"{json.dumps(k)} = {json.dumps(v)}" for k, v in value.items())
    return "\n".join(lines) + "\n"


def runtime(root):
    root = Path(root).resolve()
    home = root / ".ai-engineering/runtime/codex"
    if not home.resolve().is_relative_to(root):
        raise RuntimeError("Runtime must remain inside project")
    home.mkdir(parents=True, exist_ok=True, mode=0o700)
    cfg = home / "config.toml"
    write_new(cfg, 'cli_auth_credentials_store = "file"\nmcp_oauth_credentials_store = "file"\n')
    with cfg.open("rb") as f:
        settings = tomllib.load(f)
    for key in ("cli_auth_credentials_store", "mcp_oauth_credentials_store"):
        if settings.get(key) != "file":
            raise RuntimeError(f'Project runtime requires {key} = "file"')
    return home


def environment(root):
    env = dict(os.environ)
    for key in (
        "JIRA_EMAIL",
        "JIRA_TOKEN",
        "GITHUB_TOKEN",
        "OPENAI_API_KEY",
        "CODEX_API_KEY",
        "GH_TOKEN",
        "CODEX_HOME",
    ):
        env.pop(key, None)
    env["CODEX_HOME"] = str(runtime(root))
    return env


BUNDLED_CODEX = Path(
    "/Applications/ChatGPT.app/Contents/Resources/codex-cli/CodexCLI.app/Contents/MacOS/codex"
)


def codex_binary():
    """Resolve the CLI even when the editor does not inherit the desktop app's PATH."""
    if shutil.which("codex"):
        return "codex"
    if BUNDLED_CODEX.is_file() and os.access(BUNDLED_CODEX, os.X_OK):
        return str(BUNDLED_CODEX)
    raise SystemExit("Codex CLI unavailable. Install it or add its directory to PATH and retry.")


def codex(root, args):
    return subprocess.run([codex_binary(), *args], cwd=root, env=environment(root), check=True)


def mcp(root, args):
    if args == ["setup"]:
        for name, url in SERVERS.items():
            if input(f"Configure {name}? [y/N] ").lower() == "y":
                codex(root, ["mcp", "add", name, "--url", url])
                if name == "atlassian":
                    codex(root, ["mcp", "login", name])
        return
    if not args or args[0] not in ("add", "login", "logout", "list", "get", "remove", "help"):
        raise ValueError("Use mcp setup/add/login/logout/list/get/remove/help")
    codex(root, ["mcp", *args])


def init_extra(root, config):
    d = root / ".ai-engineering"
    write_new(d / "config.toml", config_text(config))
    write_new(
        root / ".codex/config.toml",
        "# Project-specific Codex settings; runtime MCP registration is local and ignored.\n",
    )
    ignore = d / ".gitignore"
    existing = ignore.read_text() if ignore.exists() else ""
    entries = ["runtime/", "state/", "logs/", "reports/", "worktrees/", "credentials.env"]
    missing = [x for x in entries if x not in existing.splitlines()]
    if missing:
        ignore.write_text(existing.rstrip() + "\n" + "\n".join(missing) + "\n")
    runtime(root)
    aliases = (
        "start",
        "develop",
        "review",
        "approve",
        "qa",
        "security",
        "check",
        "format",
        "format-check",
        "explore",
    )
    targets = dict.fromkeys(("init", "auth", "doctor", "codex", *aliases, "status"))
    targets.update({"mcp-setup": "mcp setup", "mcp-list": "mcp list"})
    commands = {
        name: f".PHONY: ai-{name}\nai-{name}:\n\t@$(AI_ENG) {action or name}\n"
        for name, action in targets.items()
    }
    shortcuts = {
        name: f"ifeq ($(filter {name},$(AI_ENG_SKIP)),)\n.PHONY: {name}\n{name}: ai-{name.lower()}\nendif\n"
        for name in (*aliases, "QA")
    }
    make = "AI_ENG ?= uv run ai-eng\n" + "".join(commands.values()) + "".join(shortcuts.values())
    integrate_makefile(root, targets)
    generated = d / "ai.mk"
    if not generated.exists():
        write_new(generated, make)
        return
    previous = generated.read_text()
    if "ai-qa:" in previous and "ai-explore:" not in previous:
        source = next(
            root / n for n in ("GNUmakefile", "makefile", "Makefile") if (root / n).exists()
        )
        combined = previous + "\n" + source.read_text()
        if not re.search(r"^ai-explore\s*:", combined, re.MULTILINE):
            addition = (
                "AI_ENG ?= uv run ai-eng\n" + commands["explore"]
                if "AI_ENG" not in previous
                else commands["explore"]
            )
            if not re.search(r"^explore\s*:", combined, re.MULTILINE):
                addition += shortcuts["explore"]
            generated.write_text(previous.rstrip() + "\n" + addition)


def integrate_makefile(root, targets):
    path = next(
        (root / n for n in ("GNUmakefile", "makefile", "Makefile") if (root / n).exists()),
        root / "Makefile",
    )
    text = path.read_text() if path.exists() else ""
    if re.search(r"^\s*-?include\s+\.ai-engineering/ai\.mk\s*(?:#.*)?$", text, re.MULTILINE):
        return
    existing = {
        name
        for group in re.findall(r"^ *([A-Za-z0-9_./ -]+?) *:(?!=)", text, re.MULTILINE)
        for name in group.split()
    }
    for name in targets:
        if "ai-" + name in existing:
            raise RuntimeError("Existing Make target collision: ai-" + name)
    if path.exists():
        write_new(root / ".ai-engineering/runtime" / (path.name + ".before-ai"), text)
    if existing:
        text += "\nAI_ENG_SKIP += " + " ".join(sorted(existing)) + "\n"
    if not existing and not re.search(r"^\.DEFAULT_GOAL\s*[:?+]?=", text, re.MULTILINE):
        text += "\n.DEFAULT_GOAL := ai-status\n"
    path.write_text(
        text.rstrip()
        + "\n\n# BEGIN AI ENGINEERING FRAMEWORK\ninclude .ai-engineering/ai.mk\n# END AI ENGINEERING FRAMEWORK\n"
    )


def load(root):
    with (root / ".ai-engineering/config.toml").open("rb") as f:
        return tomllib.load(f)
