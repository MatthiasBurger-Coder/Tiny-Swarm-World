"""Check the pinned template source only. Never load code from a PR checkout."""

import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import resolver

SOURCE = Path(os.environ["PCG_ROOT"]).resolve()
TARGET = Path(os.environ["PCG_TARGET"]).resolve()
LOCK = resolver.read_json(resolver.LOCK)
ROUTES = resolver.read_json(resolver.HERE / "routes.json")["routes"]
MANIFEST = "guidelines/rules.manifest.json"
STACKS = {"java", "rust", "python", "node"}
CHECKS = ("ASSETS", "MAPPINGS", "SCHEMA", "SEC-01")


def verify_source():
    revision = LOCK["revision"]
    if resolver.git(SOURCE, "rev-parse", "HEAD").decode().strip() != revision:
        raise ValueError("revision")
    if resolver.git(SOURCE, "status", "--porcelain", "--ignored"):
        raise ValueError("dirty")
    with tempfile.TemporaryDirectory() as cache:
        docs = resolver.resolve(ROUTES, ["pcg"], LOCK, Path(cache), SOURCE, read_only=True)
    for path in docs:
        if resolver.digest((SOURCE / path).read_bytes()) != LOCK["files"][path]:
            raise ValueError(f"digest mismatch: {path}")
        if path.endswith(".md"):
            for link in re.findall(r"\]\(([^)#]+)", docs[path]):
                if "://" not in link:
                    dest = (SOURCE / path).parent.joinpath(link).resolve()
                    if not dest.is_relative_to(SOURCE) or not dest.is_file():
                        raise ValueError(f"broken reference in {path}: {link}")
    return json.loads(docs[MANIFEST], object_pairs_hook=resolver.unique)


def mappings(policy):
    rules = policy["rules"]
    ids = {rule["id"] for rule in rules}
    expected = set("ARCH-01 ARCH-02 SOLID-01 CODE-01 CODE-02 CODE-03 OBS-01 DEP-01 DEP-02 SEC-01 SEC-02".split())
    if ids != expected or len(rules) != 11 or len(ids) != 11 or len({r["intent"] for r in rules}) != 11:
        return False
    for rule in rules:
        if any(not rule.get(key) for key in ("failure", "control", "intent", "owner", "applicability")):
            return False
        if rule["severity"] != ("WARN" if rule["id"] == "SOLID-01" else "ERROR"):
            return False
        if set(rule["checks"]) != STACKS or rule["severity"] not in {"WARN", "ERROR"}:
            return False
        for stack, check in rule["checks"].items():
            if check["adapter"] != stack + "." + rule["id"] or check["tool"].strip().lower() in {"", "todo", "placeholder", "tbd"}:
                return False
            if check["expected"] != ("FAIL" if rule["severity"] == "ERROR" else "PASS+WARN"):
                return False
    return True


def reference():
    try:
        candidate = resolver.git(TARGET, "show", "HEAD:.agents/capabilities/lock.json")
        if json.loads(candidate, object_pairs_hook=resolver.unique) != LOCK:
            return ".agents/capabilities/lock.json"
        config = json.loads(resolver.git(TARGET, "show", "HEAD:.agents/capabilities/pcg.json"),
                            object_pairs_hook=resolver.unique)
        if isinstance(config, dict) and config.get("entry") == MANIFEST:
            return None
    except (ValueError, subprocess.SubprocessError):
        pass
    return ".agents/capabilities/pcg.json#entry"


def scan():
    version = subprocess.check_output(["gitleaks", "version"], text=True).strip()
    if version != "8.30.1":
        return None
    result = subprocess.run(
        ["gitleaks", "dir", "--exit-code", "23", "--redact=100", "--ignore-gitleaks-allow", str(SOURCE)],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False, cwd=SOURCE,
    )
    if result.returncode:
        return "VIOLATION" if result.returncode == 23 else None
    # Inspect the requested reference as data only, with trusted scanner configuration.
    data = resolver.git(TARGET, "show", "HEAD:.agents/capabilities/pcg.json")
    result = subprocess.run(
        ["gitleaks", "stdin", "--config", str(resolver.HERE / "gitleaks.toml"), "--exit-code", "23", "--redact=100", "--ignore-gitleaks-allow"],
        input=data, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False, cwd=SOURCE,
    )
    return {0: "CLEAN", 23: "VIOLATION"}.get(result.returncode)


def evaluate():
    reasons = dict.fromkeys(CHECKS, "INCOMPLETE")
    try:
        policy = verify_source()
        if policy["schema"] == 1 and policy["approval"] == "approved" and policy["security"]["licenses"]:
            reasons["SCHEMA"] = "CLEAN"
        if mappings(policy):
            reasons["MAPPINGS"] = "CLEAN"
        if reference() is None:
            reasons["ASSETS"] = "CLEAN"
        reasons["SEC-01"] = scan() or "INCOMPLETE"
    except (OSError, KeyError, TypeError, ValueError, subprocess.SubprocessError):
        pass
    return reasons


def reconcile(reasons):
    checks = [
        dict(module=".", stack="template", adapter="template." + rule, rule=rule,
             status="PASS" if reason == "CLEAN" else "FAIL", reason=reason,
             severity="ERROR", path=(reference() or MANIFEST) if rule == "ASSETS" else ".",
             line=None, column=None, findings=[] if reason == "CLEAN" else [{"code": reason, **({"expected": MANIFEST} if rule == "ASSETS" else {})}],
             tool="Gitleaks" if rule == "SEC-01" else "resolver",
             version="8.30.1" if rule == "SEC-01" else "1")
        for rule, reason in reasons.items()
    ]
    failed = any(check["status"] == "FAIL" for check in checks)
    report = dict(schema=1, profile="template", policy=LOCK["revision"], scope=["ai-capabilities", "candidate/.agents/capabilities/lock.json", "candidate/.agents/capabilities/pcg.json"],
                  head=resolver.git(TARGET, "rev-parse", "HEAD").decode().strip(),
                  base=None, mode="full", checks=checks, decision="BLOCKED" if failed else "READY",
                  exclusions=[dict(owner="maintainer", path=".", reason="Template source only. No product qualification.")])
    return report


def main():
    stage, *args = sys.argv[1:]
    if stage == "verify":
        verify_source()
        return 0
    plan = {"policy": LOCK["revision"], "checks": list(CHECKS),
            "head": resolver.git(TARGET, "rev-parse", "HEAD").decode().strip()}
    if stage == "plan":
        print(json.dumps(plan))
    elif stage in {"evaluate", "reconcile"}:
        if resolver.read_json(Path(args[0])) != plan:
            return 1
        if stage == "evaluate":
            print(json.dumps(evaluate()))
        else:
            reasons = resolver.read_json(Path(args[1]))
            if set(reasons) != set(CHECKS) or not set(reasons.values()) <= {"CLEAN", "VIOLATION", "INCOMPLETE"}:
                return 1
            print(json.dumps(reconcile({rule: reasons[rule] for rule in CHECKS})))
    elif stage == "render":
        mode, source, output = args
        report = resolver.read_json(Path(source))
        reasons = {check["rule"]: check["reason"] for check in report["checks"]}
        if list(reasons) != list(CHECKS) or report != reconcile(reasons):
            return 1
        data = json.dumps(report, sort_keys=True, separators=(",", ":"))
        if mode == "text":
            rows = [f"[{c['status']}] {c['rule']} {c['reason']}" for c in report["checks"]]
            data = "\n".join([*rows, data, report["decision"]])
        Path(output).write_text(data + "\n", encoding="utf-8")
        print(report["decision"])
    else:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
