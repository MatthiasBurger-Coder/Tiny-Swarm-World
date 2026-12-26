"""WSL-13 evidence rules. No host access or corrective actions."""
from __future__ import annotations

from datetime import datetime
import re

from .acceptance_evidence import artifact, authenticated, canonical

REVISIONS = ("candidate", "management", "source", "guide")
TRACKS = ("platform", "upgrade", "recover_upgrade")
REQUIRED_RUNS = {("clean", "platform")} | {("existing", track) for track in TRACKS}
SOURCE_IDS = ("guest", "installation", "manager", "worker1", "worker2", "creation")


def valid_revisions(record):
    return (isinstance(record, dict) and all(isinstance(record.get(k), str) and re.fullmatch("[0-9a-f]{40}", record[k])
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
    if not isinstance(record, dict):
        return False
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


def _hex(value, size):
    return isinstance(value, str) and re.fullmatch(f"[0-9a-f]{{{size}}}", value) is not None


def _utc(value):
    if not isinstance(value, str) or not re.fullmatch(
            r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(?:\.[0-9]{1,6})?(?:Z|\+00:00)", value):
        raise ValueError("invalid UTC timestamp")
    return datetime.fromisoformat(value)


def passed(row, scenario):
    """Check observation semantics. Only audit can authenticate a whole run."""
    return (
        isinstance(row, dict) and isinstance(scenario, str) and scenario in SCENARIOS
        and row.get("scenario") == scenario
        and row.get("kind") == "windows-live" and row.get("status") == "PASS"
        and row.get("intervention") is False
        and type(row.get("exit")) is int and row["exit"] == 0
        and isinstance(row.get("actual"), dict)
        and set(row["actual"]) == set(SCENARIOS[scenario])
        and all(value is True for value in row["actual"].values())
    )


def _header(report):
    if not valid_revisions(report) or not valid_track(report):
        return False
    profile = report.get("profile")
    services = report.get("services")
    return (
        report.get("owner") == "WSL-13" and report.get("scope") == "product-acceptance"
        and isinstance(profile, str) and profile in PROFILES
        and all(_hex(report.get(k), n) for k, n in (("approval", 64), ("run", 32), ("configuration", 64)))
        and isinstance(services, list) and bool(services)
        and all(isinstance(s, str) and s.strip() for s in services) and len(set(services)) == len(services)
        and all(isinstance(report.get(k), dict) and report[k] for k in ("versions", "recovery"))
        and "pending" in report and isinstance(report.get("rows"), list)
    )


def _row_valid(row, name, run):
    if not isinstance(row, dict) or set(row) != {
        "scenario", "started", "utc", "kind", "status", "exit", "intervention",
        "expected", "actual", "run", "artifact",
    }:
        return False
    actual = row["actual"]
    if (row["run"] != run or row["scenario"] != name or row["kind"] != "windows-live"
            or row["expected"] != list(SCENARIOS[name]) or not isinstance(actual, dict)
            or not set(actual).issubset(SCENARIOS[name]) or not all(type(v) is bool for v in actual.values())
            or type(row["intervention"]) is not bool or row["artifact"] != artifact(row)):
        return False
    if row["status"] == "BLOCKED":
        return row["exit"] is None and not actual and row["intervention"]
    if type(row["exit"]) is not int:
        return False
    observed = passed(dict(row, status="PASS"), name)
    return row["status"] == ("PASS" if observed else "FAIL")


def verdict(report):
    """Validate controller state before signing. Malformed input cannot be saved as a real failure."""
    if not _header(report):
        raise ValueError("invalid report header")
    rows, pending = report["rows"], report["pending"]
    expected = scenarios(report["track"])
    if len(rows) > len(expected):
        raise ValueError("extra scenario")
    previous = None
    for index, row in enumerate(rows):
        if not _row_valid(row, expected[index], report["run"]):
            raise ValueError("invalid observation")
        start, end = _utc(row["started"]), _utc(row["utc"])
        if start > end or (previous and start < previous):
            raise ValueError("out-of-order evidence")
        previous = end
        if row["status"] != "PASS":
            if index != len(rows) - 1 or pending is not None:
                raise ValueError("execution continued after failure")
            return "FAIL"
    if pending is not None:
        if (len(rows) == len(expected) or not isinstance(pending, dict)
                or set(pending) != {"scenario", "started", "before"}
                or pending["scenario"] != expected[len(rows)] or not isinstance(pending["before"], dict)
                or set(pending["before"]) != {"host", "boot", "session"}
                or not all(isinstance(v, str) and v for v in pending["before"].values())):
            raise ValueError("invalid checkpoint")
        started = _utc(pending["started"])
        if previous and started < previous:
            raise ValueError("out-of-order checkpoint")
    return "PASS" if len(rows) == len(expected) else "INCOMPLETE"


def validated(report, key):
    if not authenticated(report, key):
        raise ValueError("unauthenticated report")
    result = verdict(report)
    if report.get("verdict") != result:
        raise ValueError("conflicting verdict")
    return result


def audit(report, key=None, *, checkpoint=False):
    try:
        result = validated(report, key)
        return "FAIL" if not checkpoint and report["pending"] is not None else result
    except (ValueError, TypeError, RecursionError):
        return "FAIL"


def qualify(*reports, key=None):
    if not reports or any(audit(r, key) != "PASS" for r in reports):
        return False
    full = {(p, t) for p in PROFILES for t in TRACKS}
    runs = {(r["profile"], r["track"]) for r in reports}
    if len(runs) != len(reports) or runs not in (REQUIRED_RUNS, full):
        return False
    if any(len({r[k] for r in reports}) != len(reports) for k in ("run", "approval")):
        return False
    if any(r[k] != reports[0][k] for r in reports for k in ("candidate", "source", "guide", "campaign")):
        return False
    for profile in PROFILES:
        group = [r for r in reports if r["profile"] == profile]
        if any(canonical(r[k]) != canonical(group[0][k])
               for r in group for k in ("services", "versions", "recovery", "configuration")):
            return False
    identities = [v for r in reports if r["track"] != "platform" for v in r["fixture"].values()]
    return len(set(identities)) == len(identities)


def save(path, report, key=None):
    """Keep the original persistence entry point separate from pure adjudication."""
    from .acceptance_store import save as publish

    publish(path, report, key)
