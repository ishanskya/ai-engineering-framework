"""Collect isolated, project-owned simulator evidence for one exploratory run."""

import json
import subprocess
import tempfile
from pathlib import Path


def capture(root, command, key):
    reports = root / ".ai-engineering/reports"
    if not reports.resolve().is_relative_to(root.resolve()):
        raise ValueError("Invalid report path")
    reports.mkdir(parents=True, exist_ok=True, mode=0o700)
    folder = Path(tempfile.mkdtemp(prefix="devices-", dir=reports)).resolve()
    if (
        not isinstance(command, list)
        or "{output}" not in command
        or not all(isinstance(s, str) for s in command)
    ):
        raise ValueError("Expected command array with {output}")
    args = [s.replace("{ticket}", key).replace("{output}", str(folder)) for s in command]
    print("Collecting simulator evidence", folder, flush=True)
    subprocess.run(
        args,
        cwd=root,
        timeout=1200,
        check=True,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    evidence = []
    for f in sorted(folder.glob("*/result.json")):
        if f.is_symlink() or f.parent.is_symlink() or f.stat().st_size > 8192:
            raise ValueError("Invalid evidence file")
        row = json.loads(f.read_text())
        if not isinstance(row, dict) or not all(
            isinstance(row.get(k), str) and row[k].strip()
            for k in ("device", "runtime", "observed")
        ):
            raise ValueError("Missing target or observation")
        images = []
        for image in sorted(f.parent.glob("*.png")):
            if image.is_symlink() or not image.is_file() or image.stat().st_size > 8000000:
                raise ValueError("Invalid screenshot")
            with image.open("rb") as stream:
                if stream.read(8) != b"\x89PNG\r\n\x1a\n":
                    raise ValueError("Invalid screenshot")
            images.append(str(image))
        if not images:
            raise ValueError("Missing screenshots")
        evidence.append({"device_run": row, "screenshots": images})
    if not evidence or sum(len(row["screenshots"]) for row in evidence) > 12:
        raise ValueError("Expected 1 to 12 screenshots")
    return evidence
