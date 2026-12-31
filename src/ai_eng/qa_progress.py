"""Local checkpoints for deterministic QA commands and individual mobile flows."""

import hashlib
import json
import subprocess


def fingerprint(*values):
    return hashlib.sha256(json.dumps(values, sort_keys=True).encode()).hexdigest()


def steps(config, key, root):
    for group in ("checks", "qa_checks"):
        for index, command in enumerate(config[group]):
            args = [arg.replace("{ticket}", key) for arg in command]
            if "{flow}" not in args:
                yield f"{group}/{index}", args, False
                continue
            paths = sorted(
                p
                for p in root.glob(config["qa_flow_glob"])
                if p.is_file() and p.stem != "config" and p.suffix in (".yaml", ".yml")
            )
            if not paths:
                raise RuntimeError("No mobile test flows matched qa_flow_glob")
            for path in paths:
                if path.is_symlink() or not path.resolve().is_relative_to(root.resolve()):
                    raise RuntimeError("Unsafe QA flow path")
                relative = str(path.relative_to(root))
                yield (
                    f"{group}/{index}/{relative}",
                    [relative if a == "{flow}" else a for a in args],
                    True,
                )


def verify(config, key, root, data, persist, checks):
    finished = data.setdefault("completed", [])
    warnings = data.setdefault("warnings", {})
    attempts = data.setdefault("driver_attempts", {})
    for label, args, mobile in steps(config, key, root):
        if label in finished:
            print("Already verified", label)
            continue
        while True:
            print("QA step", label, flush=True)
            try:
                checks([args], root)
            except subprocess.CalledProcessError as exc:
                # Only explicitly configured adapters reserve 75 for a driver outage.
                if not mobile or exc.returncode != 75 or not config.get("qa_retry_driver_errors"):
                    raise
                attempts[label] = attempts.get(label, 0) + 1
                if attempts[label] < 3:
                    persist()
                    print("Retrying only", label, flush=True)
                    continue
                warnings[label] = (
                    "ERROR: simulator driver unavailable after 3 attempts. Journey unverified."
                )
                print(label, warnings[label])
            finished.append(label)
            persist()
            break


def finish(state, data):
    status = "PASS WITH WARNINGS" if data.get("warnings") else "PASS"
    path = state / f"qa-{data['keys'][0]}-report.json"
    path.write_text(json.dumps({"status": status, **data}, indent=2) + "\n")
    print("QA", status, *data["keys"], path)
    for label, message in data.get("warnings", {}).items():
        print(label, message)
