"""Opt-in Windows controller. Never called by setup or the default quality gate."""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import sys
import uuid

from .acceptance_audit import (
    PROFILES, REVISIONS, SCENARIOS, audit, passed, qualify, save, scenarios, valid_revisions, valid_track,
)
from .acceptance_windows import (
    GUEST, WindowsLab, digest, identity, inventory, require_reservation, validate_checkout,
)

BOUNDARIES = {"logon", "reboot"}


def now():
    return datetime.now(timezone.utc).isoformat()


def resumed(pending, current):
    previous = pending["before"]
    if current["host"] != previous["host"] or current["session"] == previous["session"]:
        return False
    changed = current["boot"] != previous["boot"]
    return pending["scenario"] in BOUNDARIES and changed == (pending["scenario"] == "reboot")


def validate(config, current):
    if config["profile"] not in PROFILES or current["host"] != config["host"]:
        raise ValueError("unapproved host")
    if not valid_track(config) or not valid_revisions(config) or not config["sites"] or not config["routes"]:
        raise ValueError("missing upgrade pair or login")
    for site in config["sites"]:
        if not re.fullmatch("[a-z0-9-]+", site["name"]) or not site["path"].startswith("/"):
            raise ValueError("bad site")
        for field in ("user_env", "password_env"):
            if not os.environ.get(site[field]):
                raise ValueError("credential unavailable")
    for probe in config["apis"]:
        if not os.environ.get(probe["env"]):
            raise ValueError("API credential unavailable")
    for key in ("services", "versions", "recovery", "apis", "replicas"):
        if not config[key]:
            raise ValueError("missing lab metadata")


def metadata(config):
    settings = {k: config[k] for k in ("services", "versions", "recovery", "replicas", "sites", "apis", "routes")}
    return dict(configuration=digest(json.dumps(settings, sort_keys=True).encode()), fixture=config.get("fixture"),
                **{k: config[k] for k in (*REVISIONS, "profile", "campaign", "track", "services", "versions", "recovery")})


def start(config, approval, lab):
    distros = inventory()
    retained = config["track"] != "platform"
    if ((GUEST in distros) != retained or bool(distros - {GUEST}) != (config["profile"] == "existing")
            or (retained and GUEST not in inventory(True))):
        raise ValueError("wrong profile")
    run = uuid.uuid4().hex
    code, facts = lab.adapter("Baseline", scenarios(config["track"])[0], run)
    if code or facts.get("ready") is not True:
        raise ValueError("lab not ready")
    return dict(owner="WSL-13", scope="product-acceptance", run=run, approval=approval, pending=None, rows=[],
                **metadata(config))


def record(path, report, code, facts, intervention, status="FAIL"):
    pending = report["pending"]
    name = pending["scenario"]
    row = dict(scenario=name, kind="windows-live", started=pending["started"], utc=now(),
               expected=list(SCENARIOS[name]), actual=facts, intervention=intervention,
               exit=code, status="PASS")
    if not passed(row, name):
        row["status"] = status
    report["rows"].append(row)
    report["pending"] = None
    save(path, report)
    return row["status"] == "PASS"


def advance(path, report, lab, current):
    if audit(report) != "INCOMPLETE":
        return 0 if audit(report) == "PASS" else 1
    for name in scenarios(report["track"])[len(report["rows"]):]:
        if report["pending"]:
            if report["pending"]["scenario"] != name or not resumed(report["pending"], current):
                return 2  # uncertain outcome: never replay an action
        else:
            report["pending"] = dict(scenario=name, before=current.copy(), started=now())
            save(path, report)
            try:
                code = lab.act(name, report["run"])
            except Exception:
                record(path, report, None, {}, True, "BLOCKED")
                return 2
            if code:
                record(path, report, code, {}, False)
                return 1
            if name in BOUNDARIES:
                return 3
        try:
            code, facts, intervention = lab.observe(name, report["run"], SCENARIOS[name])
        except Exception:
            record(path, report, None, {}, True, "BLOCKED")
            return 2
        if not record(path, report, code, facts, intervention):
            return 1
    return 0


def live(plan, path, approval):
    if sys.platform != "win32":
        raise ValueError("Windows and explicit plan approval required")
    raw = plan.read_bytes()
    if digest(raw) != approval:
        raise ValueError("plan changed")
    config = json.loads(raw)
    if config["user"] != "tswoperator":
        raise ValueError("unexpected guest owner")
    require_reservation(plan, approval)
    current = identity()
    validate(config, current)
    validate_checkout(config["candidate"])
    lab = WindowsLab(plan, config, approval)
    if path.exists():
        report = json.loads(path.read_bytes())
        if report["approval"] != approval or any(report.get(k) != v for k, v in metadata(config).items()):
            raise ValueError("plan changed")
    else:
        report = start(config, approval, lab)
        save(path, report)
    return advance(path, report, lab, current)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--audit", type=Path, nargs=6)
    parser.add_argument("--plan", type=Path)
    parser.add_argument("--approve-isolated-lab")
    args = parser.parse_args()
    if args.audit:
        success = qualify(*(json.loads(p.read_bytes()) for p in args.audit))
        print("PASS" if success else "NOT QUALIFIED")
        return 0 if success else 1
    if not args.plan or not args.approve_isolated_lab or sys.platform != "win32":
        parser.error("provide six reports or an approved Windows lab")
    import msvcrt

    plan = args.plan.resolve(strict=True)
    with plan.with_suffix(".lock").open("a+b") as lock:
        msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
        return live(plan, plan.with_suffix(".report.json"), args.approve_isolated_lab)


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as error:
        print("WSL-13 stopped:", type(error).__name__, file=sys.stderr)
        sys.exit(2)
