"""Live-only WSL-12 adapter. The controller supplies an approved plan and private run directory."""
from __future__ import annotations

from datetime import datetime
import json
import os
from pathlib import Path
import re
import subprocess
import time
from uuid import UUID

from .acceptance_probes import cluster, docker
from .acceptance_windows import GUEST, PS, ROOT, command, digest, inventory, product_root, read, uses_management
from .scenario_suite import Blocked

TASK = "TinySwarmWorld-Session-TSW-Ubuntu"


def require(condition):
    if not condition:
        raise Blocked("lab prerequisite missing")


def checked(args):
    if command(args, timeout=3600, interactive=True).returncode:
        raise RuntimeError("action failed")


def registration():
    return str(UUID(read([*PS, "-Command",
                          ". ./modules/tsw_windows_wsl/session_registration.ps1; "
                          ". ./modules/tsw_windows_wsl/checkpoint.ps1; "
                          "Get-TswRegistrationId TSW-Ubuntu"])))


def protected_files(paths):
    return digest(json.dumps([digest(Path(p).read_bytes()) for p in paths]).encode())


def healthy(config, timeout=300):
    deadline = time.monotonic() + timeout
    while True:
        if GUEST in inventory(True):
            try:
                if all(cluster(config).values()):
                    return True
            except (RuntimeError, ValueError, subprocess.TimeoutExpired):
                pass
        if time.monotonic() >= deadline:
            return False
        time.sleep(5)


def interrupt_at(argv, checkpoint, stop, timeout=600):
    """Interrupt only after a fresh journal appears. Never retry a mutation."""
    deadline = time.monotonic() + timeout
    with subprocess.Popen(argv, cwd=ROOT) as process:
        try:
            while process.poll() is None and time.monotonic() < deadline:
                if checkpoint() and process.poll() is None:
                    stop()
                    return process.wait(timeout=60) != 0
                time.sleep(0.1)
            return False
        finally:
            if process.poll() is None:
                process.kill()


class ScenarioLab:
    def __init__(self, config, folder, plan, approval):
        self.cfg = config
        self.approval = approval
        self.folder = folder
        self.plan = plan
        self.state = Path(os.environ["LOCALAPPDATA"]) / "TinySwarmWorld" / "WSL"
        self.checkpoint = self.state / "TSW-Ubuntu.install.json"
        self.target = ["-Distro", GUEST, "-LinuxUser", config["user"],
                       "-Repository", config["repository"]]
        product = product_root(config) if uses_management(config) else ROOT
        self.setup_script = str(product / "setup_wsl.ps1")
        self.setup = [*PS[:2], "-File", self.setup_script, *self.target]
        self.update = [*PS[:2], "-File", str(Path(__file__).with_name("acceptance_update.ps1")),
                       "-Plan", str(plan), "-Approval", approval, "-RunId", folder.name]
        self.session = [*PS, "-File", str(product / "modules/tsw_windows_wsl/windows_session.ps1"), "-Distro", GUEST]

    def put(self, key, value):
        with (self.folder / key).open("x", encoding="utf-8") as file:
            json.dump(value, file)

    def get(self, key):
        return json.loads((self.folder / key).read_bytes())

    def guest(self, *args):
        return read(["wsl.exe", "-d", GUEST, "-u", self.cfg["user"], "--exec", *args])

    def snapshot(self):
        return {
            "others": digest(json.dumps(sorted(inventory() - {GUEST})).encode()),
            "markers": protected_files(self.cfg["protected_markers"]),
            "settings": protected_files(self.cfg.get("settings_files", [])),
        }

    def baseline(self):
        require(self.cfg.get("disposable_guest") is True and self.cfg.get("protected_markers"))
        if self.cfg["track"] != "platform":
            require(self.cfg.get("remove_disposable_guest") is False)
            self.require_running()
            uid = registration()
            require(digest(uid.encode()) == self.cfg["fixture"]["guest"])
            self.put("registration", uid)
            self.owned()
            return True
        require(GUEST not in inventory() and not self.checkpoint.exists())
        require(not (self.state / "guest.json").exists())
        require(read([*PS, "-Command", f"@(Get-ScheduledTask | Where-Object TaskName -eq '{TASK}').Count"]) == "0")
        self.put("initial", self.snapshot())
        return True

    def owned(self):
        record = json.loads((self.state / "guest.json").read_bytes())
        uid = registration()
        require(record["Status"] == "verified" and record["Revision"] == self.cfg["candidate"])
        require(record["Distro"] == GUEST and str(UUID(record["Id"])) == uid)
        require(self.get("registration") == uid and self.cfg.get("disposable_guest") is True)

    def phase(self, phase):
        try:
            row = json.loads(self.checkpoint.read_bytes())
        except (FileNotFoundError, json.JSONDecodeError):
            return False
        return (row.get("Revision") == self.cfg["candidate"] and row.get("Distro") == GUEST
                and row.get("Registration") == self.get("registration")
                and row.get("Phase") == phase and row.get("Stage") == "install")

    def owners(self):
        session = read(self.session)
        return dict(task="Session task status: Running" in session, relay=self.bridge_running())

    def bridge_running(self):
        revision = self.cfg["candidate" if self.cfg["track"] == "platform" else "management"]
        require(re.fullmatch("[0-9a-f]{40}", revision))
        expected = str(UUID(self.get("registration")))
        require(registration() == expected)
        relay = read([*PS, "-Command", ". ./modules/tsw_windows_wsl/session_registration.ps1; "
                      ". ./modules/tsw_windows_wsl/checkpoint.ps1; . ./modules/tsw_windows_wsl/stdio.ps1; "
                      f"Test-TswStdioBridge -Distro {GUEST} -Revision '{revision}' -Registration '{expected}'"])
        return relay == "True"

    def upgrade_session(self, name, mode):
        require(name in ("upgrade", "recover_upgrade") and mode in ("bind", "baseline", "check", "observe"))
        task = command([*self.update, "-Scenario", name, "-SessionCheck", mode]).returncode == 0
        require(task)
        relay = self.bridge_running()
        require(relay)
        return dict(task=task, relay=relay)

    def require_running(self):
        require(GUEST in inventory(True))

    def stop_upgrade(self):
        self.require_running()
        self.stop()
        # Confirm before waiting for the interrupted wrapper to exit.
        require(GUEST not in inventory(True))
        self.put("upgrade-stopped", self.approval)

    def await_upgrade_restart(self, timeout=300):
        # Listing running registrations is passive. An exec, even /usr/bin/true,
        # would start the guest and invalidate the recovery observation.
        self.owned()
        require(self.get("upgrade-stopped") == self.approval)
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            self.owned()
            if GUEST in inventory(True):
                self.upgrade_session("recover_upgrade", "check")
                try:
                    ready = cluster(self.cfg)
                except (RuntimeError, ValueError, subprocess.TimeoutExpired):
                    ready = {}
                if all(ready.get(key) is True for key in ("nodes", "replicas", "networks")):
                    self.upgrade_session("recover_upgrade", "check")
                    return
            time.sleep(5)
        raise Blocked("independent upgrade session recovery unavailable")

    def conflict(self):
        # site.ps1 holds the port. Require a live finding and leave the listener untouched.
        value = json.loads(read([*PS, "-File", self.setup_script, "-Preflight"]))
        conflict = any(c["Check"] == "Ingress" and c["Status"] == "warning"
                       for c in value["Checks"])
        require(conflict and 443 in value["Facts"]["OccupiedTcpPorts"])
        bridge = read([*PS, "-Command", ". ./modules/tsw_windows_wsl/diagnostics.ps1; "
                       "(Get-TswBridgeRoute).Status"])
        return dict(refused=bridge == "conflict" and self.snapshot() == self.get("initial")
                    and GUEST not in inventory(), diagnosed=conflict)

    def start(self):
        require(GUEST not in inventory(True))
        checked([*PS, "-Command", f"Start-ScheduledTask -TaskPath '\\' -TaskName '{TASK}'"])
        return healthy(self.cfg)

    def enroll_session(self):
        args = [*self.session, "-Apply", "-StartNodes", "-ApproveRootObservations"]
        if self.cfg.get("platform_service_recovery") is True:
            require(self.cfg["track"] == "platform" and self.cfg.get("disposable_guest") is True)
            script = Path(self.setup_script).parent / "modules/tsw_windows_wsl/link_session.ps1"
            link = [*PS, "-File", str(script), *self.target, "-InstallationRepository",
                    self.cfg["repository"], "-IncludeServices"]
            preview = json.loads(read(link))
            pin = preview["Digest"]
            require(preview["ServiceRecoveryEligible"] is True and preview["Enrolled"] is False
                    and preview["Controller"] == preview["Revision"] == self.cfg["candidate"]
                    and preview["Helper"] == preview["Installation"] == self.cfg["repository"]
                    and preview["Distro"] == GUEST and re.fullmatch("[A-F0-9]{64}", pin))
            self.owned()
            require(json.loads(read([*link, "-ApproveDigest", pin])) == dict(preview, Enrolled=True))
            self.put("service-pin", pin)
            args.extend(["-LinkDigest", pin, "-ApproveServiceRecovery"])
        checked(args)

    def await_session(self):
        pin = self.get("service-pin")
        require(re.fullmatch("[A-F0-9]{64}", pin))
        pending = json.loads(self.plan.with_suffix(".report.json").read_bytes())["pending"]
        started = int(datetime.fromisoformat(pending["started"]).timestamp())
        proof = f"""
$task = Get-ScheduledTask -TaskPath '\\' -TaskName '{TASK}' -ErrorAction Stop
$since = ($task | Get-ScheduledTaskInfo).LastRunTime.ToUniversalTime()
if ($task.Description.EndsWith(' recovery-nodes {pin}') -and $task.State -eq 'Running' -and
    ([DateTimeOffset]$since).ToUnixTimeSeconds() -ge {started}) {{
    $base = Join-Path $env:LOCALAPPDATA 'TinySwarmWorld/WSL/{GUEST}.session-result'
    foreach ($path in $base,"$base.services") {{
        $file = Get-Item -LiteralPath $path -ErrorAction SilentlyContinue
        if (!$file -or $file.Length -gt 160 -or $file.Attributes -band [IO.FileAttributes]::ReparsePoint -or
            $file.LastWriteTimeUtc -lt $since) {{ continue }}
        $line = [IO.File]::ReadAllText($path)
        if ($line.StartsWith('{pin} ') -and ($task | Get-ScheduledTaskInfo).LastRunTime.ToUniversalTime() -eq $since) {{
            if ($path -eq $base -and $line.EndsWith(' nodes-failed')) {{ 'nodes-failed' }}
            if ($path -ne $base -and $line.EndsWith(' services-failed')) {{ 'services-failed' }}
            if ($path -ne $base -and $line.EndsWith(' services-verified')) {{ 'services-verified' }}
        }}
    }}
}}
"""
        deadline = time.monotonic() + 780
        while time.monotonic() < deadline:
            status = read(self.session)
            if "Session task status: Running" in status:
                result = read([*PS, "-Command", proof])
                if result in ("nodes-failed", "services-failed", "services-verified") and f"reported {result}." in status:
                    self.owned()
                    if result != "services-verified":
                        raise RuntimeError(result)
                    return
            time.sleep(5)
        raise Blocked("platform service recovery unverified")

    def stop(self):
        self.owned()
        checked(["wsl.exe", "--terminate", GUEST])

    def install_interruption(self):
        require(not self.checkpoint.exists())
        interrupted = interrupt_at([*self.setup, "-Install"], lambda: self.phase("started"), self.stop)
        require(interrupted and self.phase("started"))
        # Restart the dedicated guest only. Resume remains a distinct controller action.
        self.guest("/usr/bin/true")
        return {"ok": True}

    def fault(self):
        service = self.cfg["fault_service"]
        require(service in self.cfg["services"] and re.fullmatch(r"[a-zA-Z0-9_.-]+", service))
        require(healthy(self.cfg))
        args = ("ps", "--no-trunc", "--quiet", "--filter", "label=com.docker.swarm.service.name=" + service)
        ids = docker(self.cfg["user"], *args).splitlines()
        require(len(ids) == 1 and re.fullmatch("[a-f0-9]{64}", ids[0]))
        docker(self.cfg["user"], "stop", "--timeout", "10", ids[0])
        return {"ok": ids[0] not in docker(self.cfg["user"], *args).splitlines()}

    def diagnose(self):
        before = self.snapshot(), digest(self.checkpoint.read_bytes()), self.owners()
        report = json.loads(read([*self.setup, "-Diagnose", "-SanitizedReport"]))
        after = self.snapshot(), digest(self.checkpoint.read_bytes()), self.owners()
        return dict(ok=True, readonly=before == after,
                    diagnosed=report["AccessStatus"] == "probed" and bool(report["Access"])
                    and not report["Findings"])

    def cleanup(self):
        require(self.cfg.get("track") == "platform")
        require(self.cfg.get("remove_disposable_guest") is True)
        self.owned()
        checked([*self.session, "-Remove"])
        self.owned()
        checked(["wsl.exe", "--unregister", GUEST])
        return {"ok": GUEST not in inventory()}

    def act(self, name):
        if name == "conflict":
            return self.conflict()
        if name == "prepare":
            self.put("registration", registration())
        self.owned()
        if name == "prepare":
            require(self.guest("git", "-C", self.cfg["repository"], "rev-parse", "HEAD")
                    == self.cfg["candidate"])
            return {"ok": True}
        if name == "source_baseline":
            self.upgrade_session(self.cfg["track"], "bind")
            self.require_running()
            require(command([*self.update, "-Scenario", "prepare"], timeout=1800).returncode == 0)
            self.require_running()
            require(self.guest("git", "-C", self.cfg["management_repository"], "rev-parse", "HEAD")
                    == self.cfg["management"])
            return {"ok": True}
        if name == "interrupt":
            return self.install_interruption()
        if name == "resume":
            if self.cfg.get("resume_pre_intent") is True:
                from .scenario_resume import resume_installation
                resume_installation(self)
                self.owned()
            require(self.phase("returned"))
            self.enroll_session()
            return {"ok": True}
        if name == "diagnose":
            return self.diagnose()
        if name == "wsl_restart":
            return {"ok": self.start()}
        if name == "fault":
            return self.fault()
        if name == "cleanup":
            return self.cleanup()
        from .scenario_upgrade import exercise
        return exercise(self, name)

    def observe(self, name):
        facts = self.observations(name)
        facts["intervention"] = (self.folder / "manual-intervention").exists()
        return facts

    def observations(self, name):
        if name == "cleanup":
            before, after = self.get("initial"), self.snapshot()
            return dict(removed=GUEST not in inventory(), unrelated=before["others"] == after["others"],
                        user_data=before["markers"] == after["markers"],
                        settings=before["settings"] == after["settings"])
        if name == "conflict":
            facts = self.get("act-conflict.json")["facts"]
            return dict(**facts, restored=self.get("initial") == self.snapshot())
        self.owned()
        if name == "interrupt":
            return dict(interrupted=self.get("act-interrupt.json")["facts"]["ok"],
                        journal=self.phase("started"))
        if name == "diagnose":
            return self.get("act-diagnose.json")["facts"]
        if name in ("source_baseline", "upgrade", "recover_upgrade"):
            from .scenario_upgrade import verify_source_identity
            before = name == "source_baseline"
            session = self.upgrade_session(self.cfg["track"], "baseline" if before else "observe")
            verify_source_identity(self, before)
            return dict(**self.get("act-" + name + ".json")["facts"], identity=True, **session)
        if self.cfg.get("platform_service_recovery") is True and name in ("resume", "wsl_restart", "logon", "reboot"):
            self.await_session()
        ready = healthy(self.cfg)
        if name in ("resume", "repeat"):
            return dict(installed=self.phase("returned") and ready, **self.owners())
        return dict(restarted=ready, automatic=ready, fault_seen=name == "fault" and
                    self.get("act-fault.json")["facts"]["ok"])
