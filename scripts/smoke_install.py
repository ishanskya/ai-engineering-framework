"""Exercise a built distribution in clean application checkouts without network services."""

import argparse
import os
import subprocess
import tempfile
import tomllib
from pathlib import Path


def smoke(package):
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        env = root / "env"
        subprocess.run(["uv", "venv", str(env)], check=True)
        subprocess.run(
            ["uv", "pip", "install", "--python", str(env / "bin/python"), str(package.resolve())],
            check=True,
        )
        cli = env / "bin/ai-eng"
        for dependency, expected in [("react", "selenium"), ("react-native", "maestro")]:
            app = root / dependency
            (app / "src/frontend").mkdir(parents=True)
            (app / "src/frontend/package.json").write_text(
                '{"dependencies":{"' + dependency + '":"1"}}'
            )
            (app / "pyproject.toml").write_text('[project]\nname="example"\nversion="1.0.0"\n')

            def run(*args, cwd=app):
                subprocess.run(args, cwd=cwd, check=True, env={**os.environ, "AI_ENG": str(cli)})

            run("git", "init", "-q", "-b", "develop")
            run(cli, "init", "--non-interactive")
            run(cli, "init", "--non-interactive")
            config = tomllib.loads((app / ".ai-engineering/config.toml").read_text())
            if config["testing"]["integration"] != expected:
                raise RuntimeError(f"Unexpected integration runner for {dependency}")
            run("git", "check-ignore", "-q", ".ai-engineering/runtime/codex/auth.json")
            run("make", "ai-status")
            run("make", "-n", "start", "develop", "review", "approve", "QA", "explore", "security")
            print(f"{dependency}: installed, initialized twice, selected {expected}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("package", type=Path)
    smoke(parser.parse_args().package)
