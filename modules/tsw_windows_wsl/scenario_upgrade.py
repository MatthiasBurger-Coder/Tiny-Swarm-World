"""Guarded #575 transitions. A rejected or preview-only pair cannot earn live credit."""
from __future__ import annotations

import json
from pathlib import Path
import re
import sys

from .acceptance_audit import PROFILES, valid_revisions, valid_track
from .acceptance_windows import GUEST, ROOT, command, digest, identity, inventory
from .scenario_suite import Blocked
from .scenario_windows import ScenarioLab, interrupt_at, registration, require


def invoke(argv):
    live = "-ApplyUpdate" in argv
    if live:
        require_console()
    result = command(argv, timeout=3600, interactive=live, capture_result=True)
    if result.returncode == 3:
        raise Blocked("upgrade prerequisites unavailable")
    if result.returncode:
        raise RuntimeError("upgrade failed")
    return result.stdout.decode("utf-8")


def require_console():
    if not (sys.stdin and sys.stdin.isatty() and sys.stderr and sys.stderr.isatty()):
        raise Blocked("Linux approval requires an interactive operator console")


def matches_result(output, target, status):
    for line in reversed(output.splitlines()):
        if line.lstrip().startswith(("{", "[")):
            try:
                result = json.loads(line)
            except ValueError:
                return False
            return (isinstance(result, dict) and result.get("status") == status
                    and isinstance(result.get("product"), dict)
                    and result["product"].get("revision") == target)
    return False


# Read only the atomically published file. Keep the private plan in the guest.
_READ_CHECKPOINT = """
import hashlib, json, os, stat, sys
try:
    fd = os.open(sys.argv[1], os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
except FileNotFoundError:
    print("null")
else:
    with os.fdopen(fd, "rb") as stream:
        info = os.fstat(fd)
        if (not stat.S_ISREG(info.st_mode) or info.st_uid != os.geteuid()
                or info.st_nlink != 1 or stat.S_IMODE(info.st_mode) != 0o600):
            sys.exit(1)
        checkpoint = json.load(stream)
    plan = checkpoint["plan"]
    binding = hashlib.sha256(json.dumps([plan, checkpoint["service_identities"]], sort_keys=True).encode()).hexdigest()
    print(json.dumps([checkpoint["stage"], plan["source"]["product"]["revision"],
                      plan["target"]["product"]["revision"], binding]))
"""


def guest_read(lab, *args):
    lab.require_running()
    return lab.guest(*args)


_PRIVATE_INSTALLATION = """
import hashlib, json, os, stat, subprocess, sys, uuid
from pathlib import Path
root = Path(sys.argv[1])
def require(ok):
    if not ok:
        sys.exit(1)
def private(name):
    path = root / ".tiny-swarm-world/installation" / name
    require(path.resolve(strict=True) == path)
    with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb") as stream:
        info = os.fstat(stream.fileno())
        require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1 and info.st_uid == os.geteuid()
                and stat.S_IMODE(info.st_mode) == 0o600 and 0 < info.st_size <= 4194304)
        return stream.read()
"""

_MANIFEST_MARKERS = _PRIVATE_INSTALLATION + """
manifest = json.loads(private("manifest.json"))
require(manifest["schema_version"] == 2 and manifest["host"] == "wsl2"
        and manifest.pop("product")["revision"] == sys.argv[2]
        and manifest["configuration_references"] == [])
selection = {key: manifest.pop(key) for key in
             ("service_preset", "requested_services", "resolved_services", "selection_reasons")}
require(all(selection.values()) and isinstance(selection["resolved_services"], list))
def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
print(json.dumps({"selection": digest(selection), "overrides": digest(manifest)}))
"""


_SOURCE_IDENTITY = _PRIVATE_INSTALLATION + """
def fingerprint(value):
    require(str(uuid.UUID(value)) == value)
    return hashlib.sha256(value.encode()).hexdigest()
raw = private("profile-operation.json")
creation = json.loads(raw)
manifest = json.loads(private("manifest.json"))
profile = creation["intent"]["profile"]
require(creation["installation_committed"] is True and manifest["host"] == "wsl2"
        and creation["stage"] == "completed" and creation.get("pending_action") is None
        and manifest["installation_id"] == profile["installation_id"]
        and profile["product_source_revision"] == profile["controller_revision"] == sys.argv[2]
        and manifest["product"]["revision"] == sys.argv[3])
if sys.argv[2] == sys.argv[3]:
    encoded = json.dumps(manifest, sort_keys=True, separators=(",", ":")).encode()
    require(hashlib.sha256(encoded).hexdigest() == creation["installation_manifest_sha256"])
workers = sorted(creation["worker_uuids"].items())
require([name for name, _ in workers] == ["swarm-worker-1", "swarm-worker-2"])
env = {"PATH": "/usr/bin:/bin", "LC_ALL": "C", "INCUS_CONF": "/proc/self"}
def daemon():
    output = subprocess.check_output(
        ["/usr/bin/systemctl", "show", "incus.service", "--property=LoadState,ActiveState,MainPID", "--no-pager"],
        stdin=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=10, env=env, text=True)
    state = dict(line.split("=", 1) for line in output.splitlines())
    require(state["LoadState"] == "loaded" and state["ActiveState"] == "active" and int(state["MainPID"]) > 1)
    return state["MainPID"]
pid = daemon()
rows = json.loads(subprocess.check_output(
    ["/usr/bin/incus", "--force-local", "--project", "default", "list", "--format", "json"],
    stdin=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=20, env=env))
require(daemon() == pid and len(rows) == 3)
nodes = {row["name"]: row for row in rows}
def node(name, expected):
    row = nodes[name]
    require(row["status"] == "Running" and row["config"]["volatile.uuid"] == expected
            and row["config"]["user.tiny_swarm_world.installation_id"] == manifest["installation_id"])
    return fingerprint(expected)
print(json.dumps(dict(creation=hashlib.sha256(raw).hexdigest(), installation=fingerprint(manifest["installation_id"]),
                      manager=node("swarm-manager", creation["instance_uuid"]),
                      worker1=node(*workers[0]), worker2=node(*workers[1]))))
"""


def read_source_identity(lab, before):
    cfg = lab.cfg
    root = cfg["upgrades"][cfg["track"]]["installation"]
    revision = cfg["source" if before else "candidate"]
    return json.loads(guest_read(lab, "/usr/bin/python3", "-I", "-S", "-B", "-c",
                                 _SOURCE_IDENTITY, root, cfg["source"], revision))


_SOURCE_CHECKOUT = """
import os, subprocess, sys
from pathlib import Path
root = Path(sys.argv[1])
def require(ok):
    if not ok:
        sys.exit(1)
for path in (root, root / ".git"):
    require(path.is_dir() and path.resolve(strict=True) == path
            and path.stat().st_uid == os.geteuid() and not path.stat().st_mode & 0o022)
def run(*args):
    return subprocess.check_output(args, cwd=root, stdin=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                   env={"PATH": "/usr/bin:/bin", "HOME": os.environ["HOME"]},
                                   timeout=30, text=True).rstrip("\\n")
def git(*args):
    return run("/usr/bin/git", "--no-optional-locks", "--no-replace-objects", "-c", "core.fsmonitor=false", *args)
origin = "https://github.com/MatthiasBurger-Coder/Tiny-Swarm-World.git"
require(run("/usr/bin/findmnt", "-no", "FSTYPE", "-T", ".") == "ext4")
require(git("rev-parse", "--show-toplevel") == str(root) and git("rev-parse", "HEAD") == sys.argv[2])
require(git("rev-parse", "--verify", "HEAD^{tree}") == "bb74dd6a503369f6017196bf960da9bf234a5314")
require(git("config", "--local", "--get-all", "remote.origin.url") == origin
        and git("remote", "get-url", "--all", "origin") == origin)
require(not git("status", "--porcelain", "--untracked-files=normal"))
for path in ("installation/product-upgrade.json", "installation/profile-change.json", "product/active"):
    require(not os.path.lexists(root / ".tiny-swarm-world" / path))
"""


def inspect_source(filename, approval, mode, phase):
    plan = Path(filename).resolve(strict=True)
    raw = plan.read_bytes()
    require(not plan.is_relative_to(ROOT) and digest(raw) == approval.lower())
    cfg = json.loads(raw)
    require(valid_revisions(cfg) and cfg["track"] in ("upgrade", "recover_upgrade")
            and cfg["user"] == "tswoperator" and cfg["disposable_guest"] is True
            and cfg["remove_disposable_guest"] is False and cfg["profile"] in PROFILES
            and cfg["host"] == identity()["host"])
    if mode == "draft":
        require(set(cfg["fixture"]) == {"guest"} and re.fullmatch("[a-f0-9]{32}", cfg["campaign"]))
    else:
        require(mode == "final" and valid_track(cfg))
    guests = inventory()
    require(GUEST in guests and bool(guests - {GUEST}) == (cfg["profile"] == "existing"))
    require(cfg["fixture"]["guest"] == digest(registration().encode()))
    lab = ScenarioLab(cfg, plan.parent, plan, approval)
    lab.require_running()
    if phase == "context":
        return
    require(phase == "observe")
    root = cfg["upgrades"][cfg["track"]]["installation"]
    guest_read(lab, "/usr/bin/python3", "-I", "-S", "-B", "-c", _SOURCE_CHECKOUT, root, cfg["source"])
    fixture = dict(read_source_identity(lab, True), guest=cfg["fixture"]["guest"])
    require(valid_track(dict(cfg, fixture=fixture)))
    require(mode == "draft" or fixture == cfg["fixture"])
    print(json.dumps(fixture))


def verify_source_identity(lab, before):
    observed = read_source_identity(lab, before)
    cfg = lab.cfg
    require(observed == {k: v for k, v in cfg["fixture"].items() if k != "guest"})


def interrupt_upgrade(lab, spec, apply):
    path = spec["journal"]
    require(path == spec["installation"] + "/.tiny-swarm-world/installation/product-upgrade.json")

    binding = None
    stages = ("admitted", "staging", "staged", "migrating", "migrated",
              "verifying", "verified", "switching", "switched", "committing")
    stage = -1

    def pending():
        nonlocal binding, stage
        observation = json.loads(guest_read(lab, "/usr/bin/python3", "-I", "-S", "-c", _READ_CHECKPOINT, path))
        if observation is None:
            return False
        require(isinstance(observation, list) and len(observation) == 4
                and observation[1:3] == [lab.cfg["source"], lab.cfg["candidate"]]
                and observation[0] in stages and stages.index(observation[0]) >= stage)
        require(re.fullmatch("[a-f0-9]{64}", observation[3]) and binding in (None, observation[3]))
        stage = stages.index(observation[0])
        binding = observation[3]
        return True

    def safe_to_interrupt():
        if not pending():
            return False
        lab.upgrade_session("recover_upgrade", "check")
        # The operation may have advanced while Windows inspected the task.
        require(pending())
        return True

    require(not pending())
    require_console()
    require(interrupt_at(apply, safe_to_interrupt, lab.stop_upgrade))
    require(binding is not None)
    lab.await_upgrade_restart()
    require(pending())


def exercise(lab, name):
    require(name in ("upgrade", "recover_upgrade"))
    cfg = lab.cfg
    spec = cfg.get("upgrades", {}).get(name)
    if not spec:
        raise Blocked("prepared release pair required")
    root = spec["installation"]
    require(root != cfg["repository"] and root != cfg["upgrades"][
        "upgrade" if name == "recover_upgrade" else "recover_upgrade"]["installation"])
    manifest = spec.get("markers") == "manifest-v2"
    require(manifest or "markers" not in spec)
    if manifest:
        require("overrides" not in spec and "selection" not in spec)
    paths = ("installation", "journal", "active")
    for key in paths if manifest else (*paths, "overrides", "selection"):
        require(re.fullmatch(r"/home/tswoperator/[\w./-]+", spec[key]) and ".." not in spec[key].split("/"))
    preview = [*lab.update, "-Scenario", name]
    lab.upgrade_session(name, "check")
    require(guest_read(lab, "git", "-C", root, "rev-parse", "HEAD") == cfg["source"])
    invoke(preview)
    require(spec["active"] == root + "/.tiny-swarm-world/product/active/code")

    def markers(revision):
        if manifest:
            values = json.loads(guest_read(lab, "/usr/bin/python3", "-I", "-S", "-B", "-c",
                                           _MANIFEST_MARKERS, root, revision))
            require(set(values) == {"overrides", "selection"}
                    and all(re.fullmatch("[0-9a-f]{64}", value) for value in values.values()))
            return values
        return {key: guest_read(lab, "sha256sum", "--", spec[key]).split()[0]
                for key in ("overrides", "selection")}

    old = markers(cfg["source"])
    apply = [*preview, "-ApplyUpdate"]
    recovery = name == "recover_upgrade"
    lab.put(f"act-{name}.apply.ready", lab.approval)
    if recovery:
        interrupt_upgrade(lab, spec, apply)
        lab.put(f"act-{name}.recover.ready", lab.approval)
        applied = invoke([*apply, "-RecoverUpdate"])
    else:
        applied = invoke(apply)
    require(matches_result(applied, cfg["candidate"], "completed"))
    if manifest:
        require(markers(cfg["candidate"]) == old)
    active = guest_read(lab, "git", "-C", spec["active"], "rev-parse", "HEAD")
    require(active == cfg["candidate"])
    lab.put(f"act-{name}.repeat.ready", lab.approval)
    repeated = invoke([*apply, "-Repeat"])
    require(guest_read(lab, "git", "-C", spec["active"], "rev-parse", "HEAD") == cfg["candidate"])
    new = markers(cfg["candidate"])
    return dict(ok=True, source=True, target=True,
                overrides=old["overrides"] == new["overrides"],
                selection=old["selection"] == new["selection"],
                repeat_noop=matches_result(repeated, cfg["candidate"], "no_op"),
                interrupted=recovery, recovered=recovery)
