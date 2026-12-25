"""Windows adapters for an operator-approved, disposable WSL-13 lab."""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import socket
import subprocess
import time

ROOT = Path(__file__).resolve().parents[2]
PS = ["pwsh.exe", "-NoProfile", "-NonInteractive"]
GUEST = "TSW-Ubuntu"


def digest(data):
    return hashlib.sha256(data).hexdigest()


def command(argv, timeout=90, interactive=False, capture_result=False):
    # Never include raw process output or arguments in evidence or exceptions.
    return subprocess.run(argv, cwd=ROOT, stdin=None if interactive else subprocess.DEVNULL,
                          stdout=subprocess.PIPE if capture_result or not interactive else None,
                          stderr=None if interactive else subprocess.PIPE, timeout=timeout, check=False)


def read(argv):
    result = command(argv)
    if result.returncode:
        raise RuntimeError("probe unavailable")
    return result.stdout.replace(b"\x00", b"").decode("utf-8").strip()


def require_reservation(plan, approval):
    task_args = read([*PS, "-Command", r"""
$task = Get-ScheduledTask -TaskPath '\' -TaskName 'TSW-WSL13-HostReservation' -ErrorAction Stop
$owner = $task.Principal.UserId
if ($owner -notmatch '^S-1-') {
    $owner = [Security.Principal.NTAccount]::new($owner).Translate([Security.Principal.SecurityIdentifier]).Value
}
if (@($task.Actions).Count -ne 1 -or $task.Actions[0].Execute -ne (Join-Path $PSHOME 'pwsh.exe') -or
    $owner -ne [Security.Principal.WindowsIdentity]::GetCurrent().User.Value) { exit 1 }
$task.Actions[0].Arguments
"""])
    launcher = ROOT / "modules/tsw_windows_wsl/resume_acceptance.ps1"
    if task_args != f'-NoProfile -File "{launcher}" -Plan "{plan}" -Approval {approval} -ContinueOnly':
        raise ValueError("unreserved acceptance host")


def identity():
    host = read([*PS, "-Command",
                 "(Get-ItemProperty 'HKLM:/SOFTWARE/Microsoft/Cryptography').MachineGuid"])
    boot = read([*PS, "-Command",
                 "(Get-CimInstance Win32_OperatingSystem).LastBootUpTime.ToUniversalTime().Ticks"])
    session = read(["whoami.exe", "/logonid"])
    return dict(host=digest(host.encode()), boot=boot, session=digest(session.encode()))


def inventory(running=False):
    flags = ["--running"] if running else []
    return set(read(["wsl.exe", "--list", "--quiet", *flags]).splitlines())


def validate_checkout(candidate):
    if read(["git", "rev-parse", "HEAD"]) != candidate or read(["git", "status", "--porcelain"]):
        raise ValueError("candidate mismatch")


def browser_and_routes(config):
    from playwright.sync_api import sync_playwright

    with sync_playwright() as runtime:
        browser = runtime.chromium.launch()
        try:
            for site in config["sites"]:
                host = site["name"] + ".tsw.local"
                addresses = {entry[4][0] for entry in socket.getaddrinfo(host, 443)}
                if addresses != {"127.0.0.1"}:
                    raise ValueError("unexpected route")
                context = browser.new_context(service_workers="block")
                origin = "https://" + host
                context.route("**/*", lambda route: restrict(route, origin))
                page = context.new_page()
                response = page.goto(origin + site["path"], wait_until="domcontentloaded")
                if not response or not response.ok or page.locator(site["signed_in"]).is_visible():
                    raise ValueError("login precondition")
                page.locator(site["user"]).fill(os.environ[site["user_env"]])
                page.locator(site["password"]).fill(os.environ[site["password_env"]])
                page.locator(site["submit"]).click()
                page.locator(site["signed_in"]).wait_for(state="visible")
                context.close()
        finally:
            browser.close()


def restrict(route, origin):
    if route.request.url.startswith(origin + "/"):
        route.continue_()
    else:
        route.abort()


class WindowsLab:
    def __init__(self, plan, config, approval):
        self.approval = approval
        self.plan = plan
        self.config = config
        self.script = plan.parent / "lab.ps1"

    def verify(self):
        if digest(self.plan.read_bytes()) != self.approval:
            raise ValueError("plan changed")

    def adapter(self, phase, scenario, run):
        self.verify()
        if digest(self.script.read_bytes()) != self.config["lab_sha256"]:
            raise ValueError("unapproved lab")
        interactive = phase == "Act"
        shell = PS[:2] if interactive else PS
        result = command([*shell, "-File", str(self.script), phase, scenario, run,
                          str(self.plan)], timeout=3600, interactive=interactive)
        if result.returncode == 2:
            from .scenario_suite import Blocked
            raise Blocked("scenario prerequisite missing")
        if result.returncode:
            return result.returncode, {}
        return 0, json.loads(result.stdout or b"{}")

    def setup(self, switch):
        args = [*PS[:2], "-File", str(ROOT / "setup_wsl.ps1"), "-Distro", GUEST,
                "-LinuxUser", self.config["user"], "-Repository", self.config["repository"]]
        return command([*args, *switch], timeout=3600, interactive=True).returncode

    def act(self, scenario, run):
        self.verify()
        switches = {"preview": ["-DryRun"], "repeat": ["-Install"]}
        if scenario == "resume":
            code = self.setup(["-Resume"])
            return code or self.adapter("Act", "session", run)[0]
        if scenario in switches:
            return self.setup(switches[scenario])
        if scenario in ("logon", "reboot"):
            return command(["shutdown.exe", "/l"] if scenario == "logon" else
                           ["shutdown.exe", "/r", "/t", "0"]).returncode
        return self.adapter("Act", scenario, run)[0]

    def observe(self, scenario, run, keys):
        # Listing never enters a stopped guest. Inspect passive state first.
        if "nodes" in keys:
            deadline = time.monotonic() + 300
            while GUEST not in inventory(True):
                if time.monotonic() >= deadline:
                    return 1, {}, False
                time.sleep(5)
        code, raw = self.adapter("Observe", scenario, run)
        if code:
            return code, {}, False
        facts = {key: raw.get(key) is True for key in keys}
        if "browser" in keys:
            from .acceptance_probes import api_data, cluster

            if GUEST not in inventory(True):
                return 1, {}, False
            facts.update(cluster(self.config))
            facts["browser"] = False
            facts["api"] = facts["data"] = False
            if not code and facts["routes"] and facts["nodes"]:
                browser_and_routes(self.config)
                facts["browser"] = True
                facts["api"] = facts["data"] = api_data(self.config)
        return code, facts, raw.get("intervention") is not False
