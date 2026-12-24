"""WSL-12 dispatch and assertions. Discovery and fixtures never enter a guest."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import re
import sys

from .acceptance_audit import SCENARIOS

# Only these transitions may issue commands through the live lab.
ACTIONS = {
    "act-conflict": "conflict", "confirm-environment": "prepare",
    "act-interrupt": "interrupt", "act-session": "resume",
    "act-diagnose": "diagnose", "documented-start": "wsl_restart",
    "act-fault": "fault", "act-upgrade": "upgrade",
    "act-recover_upgrade": "recover_upgrade", "act-cleanup": "cleanup",
}
OBSERVED = ("conflict", "interrupt", "resume", "repeat", "diagnose", "wsl_restart",
            "logon", "reboot", "fault", "upgrade", "recover_upgrade", "cleanup")
STEPS = {"baseline": None, **ACTIONS, **{"observe-" + key: key for key in OBSERVED}}
DIRECT = {"preview", "provision", "prepare"}


class Blocked(RuntimeError):
    """Missing prerequisite. Never substitute fixture evidence."""


def assert_context(step, run, report, config, approval):
    if step not in STEPS or not re.fullmatch("[0-9a-f]{32}", run):
        raise Blocked("unknown step or run")
    if step == "baseline":
        if report is not None:
            raise Blocked("repeated baseline")
        return
    from .acceptance_audit import audit
    if not report or audit(report) != "INCOMPLETE" or report["approval"] != approval:
        raise Blocked("inactive plan")
    if report["run"] != run or any(report[k] != config[k] for k in ("candidate", "profile", "source")):
        raise Blocked("different run")
    current = list(SCENARIOS)[len(report["rows"])]
    if not report.get("pending") or report["pending"]["scenario"] != current or STEPS[step] != current:
        raise Blocked("unexpected transition")


def dispatch(step, lab):
    if step not in STEPS:
        raise Blocked("unknown step")
    if step == "baseline":
        return {"ready": lab.baseline()}
    name = STEPS[step]
    if step in ACTIONS:
        reply = lab.act(name)
        allowed = {"ok", *SCENARIOS[name]}
        return {key: value for key, value in reply.items() if key in allowed and type(value) is bool}
    facts = lab.observe(name)
    # No free-form output, error text, arguments, or credential values cross this boundary.
    return {key: facts[key] for key in (*SCENARIOS[name], "intervention")
            if type(facts.get(key)) is bool}


def execute(step, run, plan, result):
    from .acceptance_windows import digest, identity, require_reservation, validate_checkout
    from .scenario_windows import ScenarioLab
    if sys.platform != "win32" or not plan.is_absolute() or not result.is_absolute():
        raise Blocked("not a Windows lab")
    raw = plan.read_bytes()
    approval = digest(raw)
    require_reservation(plan, approval)
    config = json.loads(raw)
    if identity()["host"] != config["host"] or config["user"] != "tswoperator":
        raise Blocked("unknown host")
    validate_checkout(config["candidate"])
    path = plan.with_suffix(".report.json")
    report = json.loads(path.read_bytes()) if path.exists() else None
    assert_context(step, run, report, config, approval)
    folder = plan.parent / run
    if folder.resolve() != folder or result != folder / (step + ".json"):
        raise Blocked("invalid evidence path")
    # Claim once before any effect, including on interruption or process death.
    with result.open("x", encoding="utf-8") as evidence:
        lab = ScenarioLab(config, folder)
        facts = dispatch(step, lab)
        if not facts or any(type(value) is not bool for value in facts.values()):
            raise Blocked("invalid observations")
        json.dump(dict(kind="windows-live", run=run, step=step, candidate=config["candidate"],
                       profile=config["profile"], facts=facts), evidence)


def main():
    parser = argparse.ArgumentParser(allow_abbrev=False)
    parser.add_argument("--list", action="store_true")
    parser.add_argument("--step", choices=STEPS)
    parser.add_argument("--run")
    parser.add_argument("--plan", type=Path)
    parser.add_argument("--result", type=Path)
    args = parser.parse_args()
    if args.list:
        print(json.dumps({"scenarios": list(SCENARIOS), "steps": STEPS}))
        return 0
    if not all((args.step, args.run, args.plan, args.result)):
        parser.error("invoke the approved #579 controller")
    try:
        execute(args.step, args.run, args.plan, args.result)
        return 0
    except (Blocked, FileNotFoundError, PermissionError):
        print("BLOCKED: prerequisite unavailable", file=sys.stderr)
        return 2
    except Exception as error:
        print("FAIL:", type(error).__name__, file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
