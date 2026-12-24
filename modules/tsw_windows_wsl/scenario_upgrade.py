"""Guarded #575 transitions. A rejected or preview-only pair cannot earn live credit."""
from __future__ import annotations

import json
import re

from .acceptance_windows import command
from .scenario_suite import Blocked
from .scenario_windows import interrupt_at, require


def invoke(argv):
    result = command(argv, timeout=3600)
    if result.returncode == 3:
        raise Blocked("unsupported release pair")
    if result.returncode:
        raise RuntimeError("upgrade failed")
    return result.stdout.decode("utf-8")


def no_op(output):
    decoder = json.JSONDecoder()
    for line in output.splitlines():
        if line.strip().startswith("{"):
            try:
                obj, _ = decoder.raw_decode(output[output.index(line):].lstrip())
            except ValueError:
                continue
            if obj.get("status") == "no_op" or obj.get("outcome") == "no_op":
                return True
    return False


def exercise(lab, name):
    require(name in ("upgrade", "recover_upgrade"))
    cfg = lab.cfg
    spec = cfg.get("upgrades", {}).get(name)
    if not spec:
        raise Blocked("prepared release pair required")
    root = spec["installation"]
    require(root != cfg["repository"] and root != cfg["upgrades"][
        "upgrade" if name == "recover_upgrade" else "recover_upgrade"]["installation"])
    for key in ("installation", "overrides", "selection", "journal", "active"):
        require(re.fullmatch(r"/home/tswoperator/[\w./-]+", spec[key]) and ".." not in spec[key].split("/"))
    preview = [*lab.setup, "-Update", "-SourceRevision", cfg["source"],
               "-TargetRevision", cfg["candidate"], "-InstallationRepository", root,
               "-ApproveRelayInspection"]
    require(lab.guest("git", "-C", root, "rev-parse", "HEAD") == cfg["source"])
    invoke(preview)

    def marker(key):
        return lab.guest("sha256sum", "--", spec[key]).split()[0]

    old = {key: marker(key) for key in ("overrides", "selection")}
    apply = [*preview, "-ApplyUpdate"]
    recovery = name == "recover_upgrade"
    if recovery:
        previous = marker("journal")
        changed = interrupt_at(apply, lambda: marker("journal") != previous, lab.stop)
        require(changed)
        lab.guest("/usr/bin/true")
        invoke([*apply, "-RecoverUpdate"])
    else:
        invoke(apply)
    active = lab.guest("git", "-C", spec["active"], "rev-parse", "HEAD")
    require(active == cfg["candidate"])
    repeated = invoke(apply)
    return dict(ok=True, source=True, target=active == cfg["candidate"],
                overrides=old["overrides"] == marker("overrides"),
                selection=old["selection"] == marker("selection"),
                repeat_noop=no_op(repeated), interrupted=recovery, recovered=recovery)
