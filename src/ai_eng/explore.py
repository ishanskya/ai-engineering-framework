"""Standalone user journeys with explicit evidence and optional device runners."""

import asyncio
import json
import subprocess
from datetime import UTC, datetime
from pathlib import Path

from .devices import capture
from .explore_agent import probe
from .jira import children, require, status

CHARTERS = {
    "exploratory": "Try unexpected inputs, double taps, cancel and relaunch. Verify no lost or duplicated work.",
    "visual": "Compare with the intended design. Check small screens, rotation, dark mode, keyboard and large text for clipping or unreachable controls.",
    "accessibility": "Complete the journey using keyboard or assistive navigation. Check labels, reading order, focus, contrast and announced errors.",
    "compatibility": "Repeat the same journey on two distinct device or browser configurations. Compare results and record both targets.",
    "offline": "Interrupt a test request in an isolated environment. Recover connectivity and retry. Check feedback, data integrity and duplicates.",
    "physical": "Use an authorized physical device. Verify touch, permissions, backgrounding, resume and relaunch on the installed build.",
}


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


def collect(config, root: Path, key, scope=None):
    charters = CHARTERS.copy()
    if config.get("explore_physical", True) is False:
        del charters["physical"]
    if config.get("explore_screen_reader", True) is False:
        charters["accessibility"] = (
            "Check accessible labels, focus order, keyboard navigation, contrast and error semantics. "
            "Screen reader operation and spoken announcements are outside scope."
        )
    baseline = []
    if config.get("explore_use_qa_checks") is True:
        for command in config.get("qa_checks", []):
            print("Running configured integration baseline", flush=True)
            try:
                run = subprocess.run(
                    [arg.replace("{ticket}", key) for arg in command],
                    cwd=root,
                    capture_output=True,
                    text=True,
                    timeout=900,
                    check=True,
                )
                baseline.append({"passed": True})
                for line in run.stdout.splitlines():
                    if line.startswith('{"ticket":'):
                        receipt = json.loads(line)
                        if receipt.get("ticket") == key:
                            baseline.append(
                                {k: receipt.get(k) for k in ("suite", "executed", "failed")}
                            )
            except (OSError, ValueError, subprocess.SubprocessError) as exc:
                return {
                    area: {
                        "status": "BLOCKED",
                        "reason": f"Integration baseline failed ({type(exc).__name__})",
                    }
                    for area in charters
                }
    if "explore_devices" in config:
        try:
            baseline.extend(capture(root, config["explore_devices"], key))
        except (OSError, ValueError, subprocess.SubprocessError) as exc:
            baseline.append({"device_error": type(exc).__name__})
    commands = config.get("explore", {})
    pending = {k: v for k, v in charters.items() if k not in commands and k != "physical"}
    results = probe(root, scope or {"key": key}, pending, baseline)
    report = {}
    for area, charter in charters.items():
        print(f"\n{area.upper()} — {charter}", flush=True)
        automatic = area in commands
        if automatic:
            command = commands[area]
            if isinstance(command, list) and all(isinstance(x, str) for x in command):
                command = [arg.replace("{ticket}", key) for arg in command]
            data = automated(command, root)
        else:
            data = results.get(area, {"reason": "Authorized physical device runner required"})
        if (
            not automatic
            and area in ("visual", "compatibility", "offline")
            and any("device_error" in b for b in baseline)
        ):
            data = {"reason": "Device run failed. Inspect the runner before retrying."}
        result = assess(area, data)
        if result["status"] == "BLOCKED" and isinstance(data, dict) and data.get("evidence"):
            result["partial_evidence"] = data["evidence"]
        if area == "physical" and not automatic:
            result["mode"] = "unconfigured"
        else:
            result["mode"] = "runner" if automatic else "agent"
        if baseline:
            result["baseline"] = baseline
        report[area] = result
    return report


def is_test(row, config):
    fields = row["fields"]
    kind = fields["issuetype"]["name"]
    if fields["issuetype"].get("subtask") or children(row) or kind in ("Story", "Bug", "Epic"):
        return False
    return kind in config.get("explore_types", ["Test", "Test Case"]) or (
        "exploratory-test" in (fields.get("labels") or [])
    )


async def prerequisites(j, row):
    """Resolve real Jira blockers independently of sprint and tester assignment."""
    keys = sorted(
        {
            j.key(link["inwardIssue"]["key"])
            for link in row["fields"].get("issuelinks") or []
            if "inwardIssue" in link and link["type"].get("name", "").casefold() == "blocks"
        }
    )
    require(keys, f"{row['key']} needs an 'is blocked by' link to a Story or Bug")
    linked = await j.search("key in (" + ",".join(keys) + ")")
    require(sorted(r["key"] for r in linked) == keys, "Cannot verify all linked prerequisites")
    for item in linked:
        fields = item["fields"]
        require(
            fields["issuetype"]["name"] in ("Story", "Bug"), f"{item['key']} must be a Story or Bug"
        )
        stage = fields["status"]
        require(
            stage["name"] in (j.s["qa"], j.s["done"])
            or stage.get("statusCategory", {}).get("key") == "done",
            f"{item['key']} is {stage['name']}. Wait for QA or Done.",
        )
    return keys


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
        try:
            dependencies = await prerequisites(j, row)
        except RuntimeError as exc:
            print(f"{key} BLOCKED: {exc}")
            issues.append(key)
            continue
        print(key, fields["summary"], fields.get("description", ""), sep="\n")
        for field in config.get("acceptance_fields", []):
            print(field, fields.get(field, ""))
        scope = {
            "key": key,
            "revision": revision,
            "development_issues": dependencies,
            **{
                f: fields.get(f)
                for f in ["summary", "description", *config.get("acceptance_fields", [])]
            },
        }
        areas = await asyncio.to_thread(collect, config, root, key, scope)
        path = directory / datetime.now(UTC).strftime(f"explore-{key}-%Y%m%dT%H%M%S%fZ.json")
        report = {
            "ticket": key,
            "development_issues": dependencies,
            "revision": revision,
            "areas": areas,
            "done": False,
        }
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
            require(
                await prerequisites(j, live) == dependencies,
                "Development links changed during testing",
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
