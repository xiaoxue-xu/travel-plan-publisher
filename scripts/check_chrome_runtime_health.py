#!/usr/bin/env python3
"""Read-only preflight for the Chrome runtime used by Xiaohongshu Diandian.

Chrome and its native browser bridge may keep exposing tab metadata after an
in-place update while page-level control already points at stale code.  This
script detects that drift before travel research starts.  It never reads
browser profiles, page content, cookies, or history.
"""

from __future__ import annotations

import json
import platform
import re
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path
from typing import Any


CHROME_APP = Path("/Applications/Google Chrome.app")
CHROME_MAIN = str(CHROME_APP / "Contents/MacOS/Google Chrome")
PLIST = str(CHROME_APP / "Contents/Info.plist")
PLUGIN_LATEST = Path.home() / ".codex/plugins/cache/openai-bundled/chrome/latest"


def run(args: list[str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        args,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        check=False,
    )


def process_rows() -> list[tuple[int, str]]:
    result = run(["ps", "ax", "-o", "pid=,command="])
    if result.returncode != 0:
        return []
    rows = []
    for line in result.stdout.splitlines():
        match = re.match(r"\s*(\d+)\s+(.*)$", line)
        if match:
            rows.append((int(match.group(1)), match.group(2)))
    return rows


def lsof_text_paths(pid: int) -> list[str]:
    result = run(["lsof", "-a", "-p", str(pid), "-d", "txt,cwd", "-Fn"])
    if result.returncode != 0:
        return []
    return [line[1:] for line in result.stdout.splitlines() if line.startswith("n")]


def lsof_text_records(pid: int) -> list[dict[str, Any]]:
    """Return loaded text files with their live inode when lsof exposes it."""

    result = run(["lsof", "-a", "-p", str(pid), "-d", "txt", "-Ffin"])
    if result.returncode != 0:
        return []
    records: list[dict[str, Any]] = []
    current: dict[str, Any] = {}
    for line in result.stdout.splitlines():
        if line.startswith("f"):
            if current.get("path"):
                records.append(current)
            current = {}
        elif line.startswith("i"):
            try:
                current["inode"] = int(line[1:])
            except ValueError:
                pass
        elif line.startswith("n"):
            current["path"] = line[1:]
    if current.get("path"):
        records.append(current)
    return records


def installed_chrome_version() -> str | None:
    if not Path(PLIST).exists():
        return None
    result = run(
        [
            "/usr/libexec/PlistBuddy",
            "-c",
            "Print :CFBundleShortVersionString",
            PLIST,
        ]
    )
    return result.stdout.strip() if result.returncode == 0 else None


def running_chrome_version(pid: int) -> str | None:
    pattern = re.compile(r"Google Chrome Framework\.framework/Versions/([^/]+)/")
    for path in lsof_text_paths(pid):
        match = pattern.search(path)
        if match:
            return match.group(1)
    return None


def process_start_epoch(pid: int) -> float | None:
    result = run(["ps", "-p", str(pid), "-o", "lstart="])
    value = result.stdout.strip()
    if result.returncode != 0 or not value:
        return None
    try:
        parsed = datetime.strptime(value, "%a %b %d %H:%M:%S %Y")
    except ValueError:
        return None
    return time.mktime(parsed.timetuple())


def iso_local(epoch: float | None) -> str | None:
    if epoch is None:
        return None
    return datetime.fromtimestamp(epoch).astimezone().isoformat()


def evaluate_runtime(state: dict[str, Any]) -> tuple[dict[str, Any], int]:
    """Classify a collected runtime snapshot without reading live processes."""

    report: dict[str, Any] = {
        "status": "unknown",
        "browser": {
            "installed_version": state.get("installed_version"),
        },
        "bridge": {
            "current_bundle_path": state.get("current_bundle_path"),
            "current_bundle_installed_at": iso_local(
                state.get("current_bundle_installed_at")
            ),
            "running_hosts": state.get("running_hosts", []),
        },
        "reasons": [],
        "action": None,
    }

    if state.get("platform") != "Darwin":
        report.update(
            status="unsupported",
            action="Use the selected browser plugin's platform diagnostics.",
        )
        return report, 0

    chrome_pids = state.get("chrome_pids", [])
    if not chrome_pids:
        report.update(
            status="not_running",
            action=(
                "Start Chrome through the supported browser recovery flow, "
                "then rerun this check."
            ),
        )
        return report, 0

    report["browser"].update(
        pid=chrome_pids[0],
        running_version=state.get("running_version"),
        started_at=iso_local(state.get("chrome_started_at")),
    )

    installed_version = state.get("installed_version")
    running_version = state.get("running_version")
    current_bundle = state.get("current_bundle_path")
    current_bundle_mtime = state.get("current_bundle_installed_at")
    chrome_started = state.get("chrome_started_at")
    running_hosts = state.get("running_hosts", [])

    if installed_version and running_version and installed_version != running_version:
        report["reasons"].append(
            "Chrome is running an older framework than the installed app."
        )

    if current_bundle and running_hosts:
        if any(
            not str(item.get("path", "")).startswith(str(current_bundle) + "/")
            for item in running_hosts
        ):
            report["reasons"].append(
                "The live ChatGPT for Chrome bridge comes from an older plugin bundle."
            )

        if any(
            item.get("live_inode") is not None
            and item.get("disk_inode") is not None
            and item["live_inode"] != item["disk_inode"]
            for item in running_hosts
        ):
            report["reasons"].append(
                "The bridge was replaced on disk, but Chrome is still running the pre-reinstall binary."
            )

    if (
        chrome_started is not None
        and current_bundle_mtime is not None
        and chrome_started < current_bundle_mtime
    ):
        report["reasons"].append(
            "Chrome and its extension worker started before the current plugin bundle was installed."
        )

    if report["reasons"]:
        report.update(
            status="restart_required",
            action=(
                "After saving unsaved browser work, fully quit Chrome and reopen it; "
                "then rerun this check before controlling any page."
            ),
        )
        return report, 2

    report.update(
        status="healthy",
        action=(
            "Proceed to the documented page-level smoke test before opening "
            "Xiaohongshu Diandian."
        ),
    )
    return report, 0


def collect_runtime_state() -> dict[str, Any]:
    rows = process_rows()
    chrome_pids = [
        pid
        for pid, command in rows
        if command == CHROME_MAIN or command.startswith(CHROME_MAIN + " ")
    ]
    chrome_pid = chrome_pids[0] if chrome_pids else None

    current_bundle = None
    if PLUGIN_LATEST.exists():
        try:
            current_bundle = str(PLUGIN_LATEST.resolve())
        except OSError:
            pass
    current_bundle_mtime = None
    if current_bundle:
        try:
            current_bundle_mtime = Path(current_bundle).stat().st_mtime
        except OSError:
            pass

    host_rows = [
        (pid, command)
        for pid, command in rows
        if "/ChatGPT for Chrome chrome-extension://" in command
    ]
    running_hosts = []
    for pid, _ in host_rows:
        for record in lsof_text_records(pid):
            path = str(record.get("path", ""))
            if path.endswith("/ChatGPT for Chrome"):
                disk_inode = None
                try:
                    disk_inode = Path(path).stat().st_ino
                except OSError:
                    pass
                running_hosts.append(
                    {
                        "pid": pid,
                        "path": path,
                        "live_inode": record.get("inode"),
                        "disk_inode": disk_inode,
                        "started_at": iso_local(process_start_epoch(pid)),
                    }
                )
                break

    return {
        "platform": platform.system(),
        "chrome_pids": chrome_pids,
        "installed_version": installed_chrome_version(),
        "running_version": (
            running_chrome_version(chrome_pid) if chrome_pid is not None else None
        ),
        "chrome_started_at": (
            process_start_epoch(chrome_pid) if chrome_pid is not None else None
        ),
        "current_bundle_path": current_bundle,
        "current_bundle_installed_at": current_bundle_mtime,
        "running_hosts": running_hosts,
    }


def main() -> int:
    report, exit_code = evaluate_runtime(collect_runtime_state())
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return exit_code


if __name__ == "__main__":
    sys.exit(main())
