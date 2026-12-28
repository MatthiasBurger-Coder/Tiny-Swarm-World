"""WSL-12 dispatch and assertions. Discovery and fixtures never enter a guest."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import re
import sys

from .acceptance_audit import REVISIONS, SCENARIOS, scenarios, valid_revisions, valid_track

# Only these transitions may issue commands through the live lab.
ACTIONS = {
    "act-conflict": "conflict", "confirm-environment": "prepare",
    "act-interrupt": "interrupt", "act-session": "resume",
    "act-diagnose": "diagnose", "documented-start": "wsl_restart",
    "act-fault": "fault", "act-source_baseline": "source_baseline", "act-upgrade": "upgrade",
    "act-recover_upgrade": "recover_upgrade", "act-cleanup": "cleanup",
}
OBSERVED = ("conflict", "interrupt", "resume", "repeat", "diagnose", "wsl_restart",
            "logon", "reboot", "fault", "source_baseline", "upgrade", "recover_upgrade", "cleanup")
STEPS = {"baseline": None, **ACTIONS, **{"observe-" + key: key for key in OBSERVED}}
DIRECT = {"preview", "provision", "prepare"}


class Blocked(RuntimeError):
    """Missing prerequisite. Never substitute fixture evidence."""


def assert_context(step, run, report, config, approval, key=None):
    if not valid_track(config) or not valid_revisions(config) or step not in STEPS or not re.fullmatch("[0-9a-f]{32}", run):
        raise Blocked("unknown step or run")
    if step == "baseline":
        if report is not None:
            raise Blocked("repeated baseline")
        return
    from .acceptance_audit import audit
    if not report or audit(report, key, checkpoint=True) != "INCOMPLETE" or report["approval"] != approval:
        raise Blocked("inactive plan")
    if report["run"] != run or any(report.get(k) != config.get(k) for k in (*REVISIONS, "profile", "track", "campaign", "fixture")):
        raise Blocked("different run")
    current = scenarios(config["track"])[len(report["rows"])]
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


def approved_context(step, run, plan):
    from .acceptance_windows import digest, identity, product_root, require_reservation
    if sys.platform != "win32" or not plan.is_absolute():
        raise Blocked("not a Windows lab")
    raw = plan.read_bytes()
    approval = digest(raw)
    require_reservation(plan, approval)
    config = json.loads(raw)
    if identity()["host"] != config["host"] or config["user"] != "tswoperator":
        raise Blocked("unknown host")
    product_root(config)
    path = plan.with_suffix(".report.json")
    from .acceptance_evidence import public_key, read_report
    report = read_report(path) if path.exists() else None
    assert_context(step, run, report, config, approval, public_key())
    folder = plan.parent / run
    if folder.resolve() != folder:
        raise Blocked("invalid run directory")
    return config, approval, folder


def claim_management(plan_path, approval, run, scenario, phase):
    from .scenario_windows import ScenarioLab
    plan = Path(plan_path)
    step = "act-source_baseline" if phase in ("stage", "bind") else "act-" + scenario
    if phase == "baseline":
        step = "observe-source_baseline"
    if phase == "observe":
        step = "observe-" + scenario
    config, expected, folder = approved_context(step, run, plan)
    if scenario != "prepare" and scenario != config["track"]:
        raise Blocked("wrong source installation")
    phases = {"prepare": ("stage",), "upgrade": ("preview", "apply", "repeat"),
              "recover_upgrade": ("preview", "apply", "recover", "repeat")}
    inspection = scenario in ("upgrade", "recover_upgrade") and phase in ("bind", "baseline", "check", "observe")
    if approval != expected or (not inspection and phase not in phases.get(scenario, ())):
        raise Blocked("invalid handoff")
    result = folder / (step + ".json")
    if not result.is_file() or result.resolve() != result or result.stat().st_size:
        raise Blocked("inactive handoff")
    ScenarioLab(config, folder, plan, approval).owned()
    if inspection:
        return
    # A pending action can span multiple calls. Claim each ordered transition once.
    markers = [folder / f"{step}.{name}.claim" for name in phases[scenario]]
    index = phases[scenario].index(phase)
    if any(path.is_file() != (i < index) for i, path in enumerate(markers)):
        raise Blocked("repeated or out-of-order handoff")
    if index:
        # A claim alone only proves that the previous process started.
        ready = folder / f"{step}.{phase}.ready"
        if not ready.is_file() or ready.resolve() != ready or json.loads(ready.read_bytes()) != approval:
            raise Blocked("missing verified transition")
    markers[index].touch(exist_ok=False)


def execute(step, run, plan, result):
    from .scenario_windows import ScenarioLab
    config, approval, folder = approved_context(step, run, plan)
    if result != folder / (step + ".json"):
        raise Blocked("invalid evidence path")
    # Claim once before any effect, including on interruption or process death.
    with result.open("x", encoding="utf-8") as evidence:
        lab = ScenarioLab(config, folder, plan, approval)
        facts = dispatch(step, lab)
        if not facts or any(type(value) is not bool for value in facts.values()):
            raise Blocked("invalid observations")
        json.dump(dict(kind="windows-live", run=run, step=step, candidate=config["candidate"],
                       management=config["management"], profile=config["profile"], facts=facts), evidence)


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
