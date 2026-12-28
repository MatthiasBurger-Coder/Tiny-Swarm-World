"""Opt-in Windows controller. Never called by setup or the default quality gate."""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import sys
from time import monotonic_ns
import uuid

from .acceptance_audit import (
    PROFILES, REVISIONS, SCENARIOS, audit, passed, qualify, scenarios, verdict, valid_revisions, valid_track,
)
from .acceptance_evidence import artifact, payload, public_key, read_report, signing_key
from .acceptance_store import save
from .acceptance_windows import (
    GUEST, ProbeError, WindowsLab, digest, identity, inventory, product_root, require_reservation, site_login,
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
    if "platform_service_recovery" in config and (
        config["platform_service_recovery"] is not True or config["track"] != "platform"
        or config.get("disposable_guest") is not True or config.get("portainer_auth") != "internal-test"
    ):
        raise ValueError("unexpected platform recovery policy")
    if "resume_pre_intent" in config and (
        config["resume_pre_intent"] is not True or config["track"] != "platform"
        or config.get("guest_prerequisites") != "operator"
        or config.get("portainer_auth") != "internal-test" or config.get("disposable_guest") is not True
    ):
        raise ValueError("unexpected installation continuation policy")
    for site in config["sites"]:
        if not re.fullmatch("[a-z0-9-]+", site["name"]) or not site["path"].startswith("/"):
            raise ValueError("bad site")
        if "portainer_auth" in config:
            site_login(config, site)
        elif not all(os.environ.get(site[field]) for field in ("user_env", "password_env")):
            raise ValueError("credential unavailable")
    for probe in config["apis"]:
        if "portainer_auth" in config:
            if (len(config["apis"]) != 1 or probe["name"] != "portainer"
                    or probe["header"].lower() != "authorization"):
                raise ValueError("unexpected test API")
        elif not os.environ.get(probe["env"]):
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


def _publish(path, report, signer):
    report["verdict"] = verdict(report)
    report["signature"] = signer.sign(payload(report)).hex()
    save(path, report, signer.public_key())


def record(path, report, signer, code, facts, intervention, status="FAIL"):
    pending = report["pending"]
    name = pending["scenario"]
    row = dict(run=report["run"], scenario=name, kind="windows-live", started=pending["started"], utc=now(),
               expected=list(SCENARIOS[name]), actual=facts, intervention=intervention,
               exit=code, status="PASS")
    if not isinstance(facts, dict) or type(intervention) is not bool or any(
        k not in SCENARIOS[name] or type(v) is not bool for k, v in facts.items()
    ):
        row.update(actual={}, intervention=True)
    if not passed(row, name):
        row["status"] = status
    row["artifact"] = artifact(row)
    report["rows"].append(row)
    report["pending"] = None
    _publish(path, report, signer)
    return row["status"] == "PASS"


def _diagnose_block(path, phase, error, started):
    """Keep only fixed categories and controller line numbers outside signed evidence."""
    location = "controller"
    operation = "controller"
    frame = error.__traceback__
    while frame:
        module = frame.tb_frame.f_globals.get("__name__")
        name = frame.tb_frame.f_code.co_name
        if module in ("modules.tsw_windows_wsl.acceptance_windows", "modules.tsw_windows_wsl.acceptance_probes"):
            if name in ("adapter", "inventory", "cluster", "check_bootstrap", "browser_and_routes", "api_data"):
                operation = name
        for source in ("acceptance_windows", "acceptance_probes", "scenario_suite"):
            if module == f"modules.tsw_windows_wsl.{source}":
                location = f"{source} {frame.tb_lineno}"
        frame = frame.tb_next
    category = type(error).__name__
    if category not in ("TimeoutError", "TimeoutExpired", "ValueError", "RuntimeError",
                         "ConnectionError", "SSLError", "Blocked", "Error", "OSError"):
        category = "other"
    if type(error) is ProbeError and type(error.code) is int:
        category = f"probe {error.operation} {error.code}"
    try:
        with path.with_suffix(".diagnostic").open("x", encoding="ascii") as output:
            elapsed = (monotonic_ns() - started) // 1_000_000
            output.write(f"{phase} {category} {location} operation={operation} elapsed_ms={elapsed}\n")
    except OSError:
        pass


def advance(path, report, lab, current, signer):
    state = audit(report, signer.public_key(), checkpoint=True)
    if state != "INCOMPLETE":
        return 0 if state == "PASS" else 1
    for name in scenarios(report["track"])[len(report["rows"]):]:
        if report["pending"]:
            if report["pending"]["scenario"] != name or not resumed(report["pending"], current):
                return 2  # uncertain outcome: never replay an action
        else:
            report["pending"] = dict(scenario=name, before=current.copy(), started=now())
            _publish(path, report, signer)
            started = monotonic_ns()
            try:
                code = lab.act(name, report["run"])
            except Exception as error:
                record(path, report, signer, None, {}, True, "BLOCKED")
                _diagnose_block(path, "action", error, started)
                return 2
            if code:
                record(path, report, signer, code, {}, False)
                return 1
            if name in BOUNDARIES:
                return 3
        started = monotonic_ns()
        try:
            code, facts, intervention = lab.observe(name, report["run"], SCENARIOS[name])
        except Exception as error:
            record(path, report, signer, None, {}, True, "BLOCKED")
            _diagnose_block(path, "observation", error, started)
            return 2
        if not record(path, report, signer, code, facts, intervention):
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
    signer = signing_key()
    require_reservation(plan, approval)
    current = identity()
    validate(config, current)
    lab = WindowsLab(plan, config, approval, product_root(config))
    if path.exists():
        report = read_report(path)
        if audit(report, signer.public_key(), checkpoint=True) == "FAIL":
            return 1
        if report["approval"] != approval or any(report.get(k) != v for k, v in metadata(config).items()):
            raise ValueError("plan changed")
    else:
        report = start(config, approval, lab)
        _publish(path, report, signer)
    return advance(path, report, lab, current, signer)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--audit", type=Path, nargs="+")
    parser.add_argument("--plan", type=Path)
    parser.add_argument("--approve-isolated-lab")
    args = parser.parse_args()
    if args.audit:
        try:
            success = qualify(*(read_report(p) for p in args.audit), key=public_key())
        except (OSError, ValueError, RecursionError, ImportError):
            success = False
        print("PASS" if success else "NOT QUALIFIED")
        return 0 if success else 1
    if not args.plan or not args.approve_isolated_lab or sys.platform != "win32":
        parser.error("provide four reports, a full legacy set of six, or an approved Windows lab")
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
