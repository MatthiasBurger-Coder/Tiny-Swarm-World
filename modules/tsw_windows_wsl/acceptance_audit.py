"""WSL-13 evidence rules. No host access or corrective actions."""
from __future__ import annotations

import json
from pathlib import Path
import re

REVISIONS = ("candidate", "management", "source", "guide")
TRACKS = ("platform", "upgrade", "recover_upgrade")
SOURCE_IDS = ("guest", "installation", "manager", "worker1", "worker2", "creation")


def valid_revisions(record):
    return (all(isinstance(record.get(k), str) and re.fullmatch("[0-9a-f]{40}", record[k])
                for k in REVISIONS)
            and len({record["candidate"], record["management"], record["source"]}) == 3)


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
    "source_baseline": ("identity", *OWNERS, *HEALTH),
    "upgrade": ("identity", *UPGRADE, *OWNERS, *HEALTH),
    "recover_upgrade": ("identity", "interrupted", "recovered", *UPGRADE, *OWNERS, *HEALTH),
    "cleanup": ("unrelated", "user_data", "settings", "removed"),
}


def scenarios(track):
    if track == "platform":
        return tuple(k for k in SCENARIOS if k not in ("source_baseline", "upgrade", "recover_upgrade"))
    if track not in TRACKS:
        raise ValueError("unknown acceptance track")
    return ("source_baseline", track)


def valid_track(record):
    track = record.get("track")
    fixture = record.get("fixture")
    if track not in TRACKS or not isinstance(record.get("campaign"), str) or not re.fullmatch(
            "[0-9a-f]{32}", record["campaign"]):
        return False
    if track == "platform":
        return fixture is None
    return (isinstance(fixture, dict) and set(fixture) == set(SOURCE_IDS)
            and all(isinstance(v, str) and re.fullmatch("[0-9a-f]{64}", v) for v in fixture.values())
            and len(set(fixture.values())) == len(SOURCE_IDS))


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
    if not valid_revisions(report) or not valid_track(report):
        return "FAIL"
    rows = report["rows"]
    expected = scenarios(report["track"])
    valid = (
        report["profile"] in PROFILES and report.get("pending") is None
        and len(rows) == len(expected)
        and all(passed(row, name) for name, row in zip(expected, rows))
    )
    if valid:
        return "PASS"
    if report["profile"] in PROFILES and len(rows) < len(expected) and all(
        passed(row, name) for name, row in zip(expected, rows)
    ):
        return "INCOMPLETE"
    return "FAIL"


def qualify(*reports):
    required = {(p, t) for p in PROFILES for t in TRACKS}
    if len(reports) != len(required) or any(audit(r) != "PASS" for r in reports):
        return False
    if {(r["profile"], r["track"]) for r in reports} != required:
        return False
    for key, size in (("run", 32), ("approval", 64)):
        if (any(not isinstance(r.get(key), str) or not re.fullmatch(f"[0-9a-f]{{{size}}}", r[key])
                for r in reports) or len({r[key] for r in reports}) != len(reports)):
            return False
    if any(r[k] != reports[0][k] for r in reports for k in (*REVISIONS, "campaign")):
        return False
    if any(not isinstance(r.get("configuration"), str) or not re.fullmatch("[0-9a-f]{64}", r["configuration"])
           for r in reports):
        return False
    for profile in PROFILES:
        group = [r for r in reports if r["profile"] == profile]
        if any(not r.get(k) or r[k] != group[0].get(k)
               for r in group for k in ("services", "versions", "recovery", "configuration")):
            return False
    identities = [v for r in reports if r["track"] != "platform" for v in r["fixture"].values()]
    return len(set(identities)) == len(identities)


def save(path: Path, report):
    report["verdict"] = audit(report)
    temp = path.with_suffix(".tmp")
    temp.write_text(json.dumps(report, indent=2), encoding="utf-8")
    temp.replace(path)
    lines = [f'# WSL-13 {report["run"]} · {report["profile"]} · {report["track"]} · {report["verdict"]}',
             "", f'Campaign `{report["campaign"]}`',
             "", f'Candidate `{report["candidate"]}`', "",
             f'Management `{report["management"]}`', "",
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
