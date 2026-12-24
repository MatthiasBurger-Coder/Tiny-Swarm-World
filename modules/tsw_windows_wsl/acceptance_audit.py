"""WSL-13 evidence rules. No host access or corrective actions."""
from __future__ import annotations

import json
from pathlib import Path

PROFILES = {"clean", "existing"}
HEALTH = ("nodes", "replicas", "networks", "routes", "browser", "api", "data")
OWNERS = ("relay", "task")
UPGRADE = ("source", "target", "overrides", "selection", "repeat_noop")
SCENARIOS = {
    "preview": ("readonly",),
    "conflict": ("refused", "diagnosed", "restored"),
    "provision": ("wsl2", "binding", "revision"),
    "prepare": ("prepared",),
    "interrupt": ("interrupted", "journal"),
    "resume": ("installed", *OWNERS, *HEALTH),
    "repeat": (*OWNERS, *HEALTH),
    "diagnose": ("readonly", "diagnosed"),
    "wsl_restart": ("restarted", *HEALTH),
    "logon": ("automatic", *HEALTH),
    "reboot": ("automatic", *HEALTH),
    "fault": ("fault_seen", "automatic", *HEALTH),
    "upgrade": (*UPGRADE, *OWNERS, *HEALTH),
    "recover_upgrade": ("interrupted", "recovered", *UPGRADE, *OWNERS, *HEALTH),
    "cleanup": ("unrelated", "user_data", "settings", "removed"),
}


def passed(row, scenario):
    """Do not trust a supplied verdict or truthy string."""
    return (
        row.get("scenario") == scenario
        and row.get("kind") == "windows-live" and row.get("status") == "PASS"
        and row.get("intervention") is False
        and type(row.get("exit")) is int and row["exit"] == 0
        and all(row.get("actual", {}).get(key) is True for key in SCENARIOS[scenario])
    )


def audit(report):
    rows = report["rows"]
    valid = (
        report["profile"] in PROFILES and report.get("pending") is None
        and len(rows) == len(SCENARIOS)
        and all(passed(row, name) for name, row in zip(SCENARIOS, rows))
    )
    if valid:
        return "PASS"
    if report["profile"] in PROFILES and len(rows) < len(SCENARIOS) and all(
        passed(row, name) for name, row in zip(SCENARIOS, rows)
    ):
        return "INCOMPLETE"
    return "FAIL"


def qualify(left, right):
    return (
        {left["profile"], right["profile"]} == PROFILES
        and left["run"] != right["run"]
        and left["approval"] != right["approval"]
        and all(left[key] == right[key] for key in ("candidate", "source", "guide"))
        and audit(left) == audit(right) == "PASS"
    )


def save(path: Path, report):
    report["verdict"] = audit(report)
    temp = path.with_suffix(".tmp")
    temp.write_text(json.dumps(report, indent=2), encoding="utf-8")
    temp.replace(path)
    lines = [f'# WSL-13 {report["run"]} · {report["profile"]} · {report["verdict"]}',
             "", f'Candidate `{report["candidate"]}`', "",
             "| UTC | Scenario | Verdict | Missing or failed observations |",
             "|---|---|---|---|"]
    for index, row in enumerate(report["rows"]):
        name = row["scenario"]
        gaps = [k for k in SCENARIOS[name] if row["actual"].get(k) is not True]
        lines.append(f'| {row["utc"]} | [{name}]({path.name}#/rows/{index}) | '
                     f'{row["status"]} | {", ".join(gaps)} |')
    if report.get("pending"):
        lines.extend(["", "Checkpoint pending: " + report["pending"]["scenario"]])
    path.with_suffix(".md").write_text("\n".join(lines) + "\n", encoding="utf-8")
