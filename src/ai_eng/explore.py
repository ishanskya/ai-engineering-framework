"""Standalone user journeys with explicit evidence and optional device runners."""

import asyncio
import json
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path

from .jira import children, require, status

CHARTERS = {
    "exploratory": "Try unexpected inputs, double taps, cancel and relaunch. Verify no lost or duplicated work.",
    "visual": "Compare with the intended design. Check small screens, rotation, dark mode, keyboard and large text for clipping or unreachable controls.",
    "accessibility": "Complete the journey using keyboard or assistive navigation. Check labels, reading order, focus, contrast and announced errors.",
    "compatibility": "Repeat the same journey on two distinct device or browser configurations. Compare results and record both targets.",
    "offline": "Interrupt a test request in an isolated environment. Recover connectivity and retry. Check feedback, data integrity and duplicates.",
    "physical": "Use an authorized physical device. Verify touch, permissions, backgrounding, resume and relaunch on the installed build.",
}


def manual(area):
    if not sys.stdin.isatty():
        return {}
    print("Use disposable accounts. Omit secrets and personal data.")
    try:
        verdict = input("PASS, FAIL or Enter to mark blocked: ").strip().upper()
        if verdict not in ("PASS", "FAIL"):
            return {}
        targets = input("Device/OS or browser versions (comma separated): ")
        evidence = input("Journey, expected result, observation and evidence reference: ")
        physical = area == "physical" and input("Real hardware used? [y/N] ").lower() == "y"
        return {
            "status": verdict,
            "targets": targets.split(","),
            "evidence": evidence,
            "physical": physical,
        }
    except EOFError:
        return {}


def automated(command, root):
    if (
        not isinstance(command, list)
        or not command
        or not all(isinstance(x, str) and x for x in command)
    ):
        return {"reason": "Expected a non-empty command array"}
    try:
        result = subprocess.run(
            command, cwd=root, check=False, capture_output=True, text=True, timeout=900
        )
        if result.returncode:
            return {"reason": f"Runner exited {result.returncode}"}
        return json.loads(result.stdout)
    except (OSError, ValueError, subprocess.TimeoutExpired) as exc:
        return {"reason": type(exc).__name__}


def assess(area, data):
    if not isinstance(data, dict):
        return {"status": "BLOCKED", "reason": "Invalid result"}
    targets = data.get("targets")
    if not isinstance(targets, list):
        targets = []
    targets = sorted({x.strip() for x in targets if isinstance(x, str) and x.strip()})
    evidence = data.get("evidence")
    verdict = data.get("status")
    if (
        not targets
        or verdict not in ("PASS", "FAIL")
        or not isinstance(evidence, str)
        or not evidence.strip()
    ):
        return {
            "status": "BLOCKED",
            "reason": data.get("reason") or "Missing target, verdict or evidence",
        }
    if area == "physical" and data.get("physical") is not True:
        return {"status": "BLOCKED", "reason": "Physical device not confirmed"}
    if area == "compatibility" and len({x.casefold() for x in targets}) < 2:
        return {"status": "BLOCKED", "reason": "Two distinct configurations required"}
    return {
        "status": verdict,
        "targets": targets,
        "evidence": evidence.strip(),
        "physical": data.get("physical") is True,
    }


def collect(config, root: Path, key):
    commands = config.get("explore", {})
    report = {}
    for area, charter in CHARTERS.items():
        print(f"\n{area.upper()} — {charter}", flush=True)
        automatic = area in commands
        if automatic:
            command = commands[area]
            if isinstance(command, list) and all(isinstance(x, str) for x in command):
                command = [arg.replace("{ticket}", key) for arg in command]
            data = automated(command, root)
        else:
            data = manual(area)
        result = assess(area, data)
        result["mode"] = "runner" if automatic else "manual"
        report[area] = result
    return report


def is_test(row, config):
    fields = row["fields"]
    kind = fields["issuetype"]["name"]
    if children(row) or kind in ("Story", "Bug", "Epic"):
        return False
    return kind in config.get("explore_types", ["Test", "Test Case"]) or (
        "exploratory-test" in (fields.get("labels") or [])
    )


async def run(j, config, root, revision):
    sprint, rows = await j.active()
    mine = {r["key"] for r in await j.assigned("dev")}
    selected = [
        r for r in rows if r["key"] in mine and status(r) == j.s["dev"] and is_test(r, config)
    ]
    if not selected:
        print("No assigned In Progress test tickets in this sprint.")
        return
    directory = root / ".ai-engineering/reports"
    require(
        directory.resolve().is_relative_to(root.resolve()),
        "Report directory must remain inside the project",
    )
    directory.mkdir(parents=True, exist_ok=True, mode=0o700)
    issues = []
    for row in selected:
        key = row["key"]
        fields = row["fields"]
        print(key, fields["summary"], fields.get("description", ""), sep="\n")
        for field in config.get("acceptance_fields", []):
            print(field, fields.get(field, ""))
        areas = await asyncio.to_thread(collect, config, root, key)
        path = directory / datetime.now(UTC).strftime(f"explore-{key}-%Y%m%dT%H%M%S%fZ.json")
        report = {"ticket": key, "revision": revision, "areas": areas, "done": False}
        path.write_text(json.dumps(report, indent=2) + "\n")
        try:
            current_sprint, current = await j.active()
            live = next((r for r in current if r["key"] == key), None)
            require(
                current_sprint == sprint
                and live
                and is_test(live, config)
                and status(live) == j.s["dev"]
                and key in {r["key"] for r in await j.assigned("dev")},
                "Ticket or sprint changed. Inspect the local report.",
            )
            for area, result in areas.items():
                if result["status"] == "FAIL":
                    detail = (
                        f"{area} failure on {', '.join(result['targets'])}\n{result['evidence']}"
                    )
                    bug, created = await j.defect(detail, key)
                    result["bug"] = bug
                    result["created"] = created
            if all(r["status"] in ("PASS", "FAIL") for r in areas.values()):
                await j.move([key], "dev", "done")
                report["done"] = True
        finally:
            path.write_text(json.dumps(report, indent=2) + "\n")
            print(f"\n--- {key} exploration report ---")
            for area, result in areas.items():
                link = ""
                if "bug" in result:
                    action = "Created" if result["created"] else "Existing"
                    link = f"{action} {config['jira_url'].rstrip('/')}/browse/{result['bug']}"
                elif result["status"] == "FAIL":
                    link = "Bug filing unconfirmed"
                print(
                    area, result["status"], result.get("reason", result.get("evidence", "")), link
                )
            print("Done" if report["done"] else "Completion unconfirmed", path)
        if not report["done"] or any(r["status"] == "FAIL" for r in areas.values()):
            issues.append(key)
    require(not issues, "Failed or blocked checks. See reports for " + ", ".join(issues))
