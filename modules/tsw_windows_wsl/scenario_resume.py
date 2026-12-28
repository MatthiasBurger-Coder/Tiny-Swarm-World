"""Reconcile a platform interruption inside the single claimed act-session step."""
from __future__ import annotations

import json
from pathlib import Path

from .acceptance_windows import GUEST, command, read
from .scenario_suite import approved_context
from .scenario_windows import require


# Run the pinned guest's own decision under its installation lease. A missing
# file, failed probe or diagnostic snapshot cannot authorize another Install.
_PROBE = """set -eu
test "$WSL_DISTRO_NAME" = TSW-Ubuntu
test "$(/usr/bin/id -un)" = tswoperator
test "$(pwd -P)" = "$1"
test "$(/usr/bin/git rev-parse --verify HEAD)" = "$2"
dirty=$(/usr/bin/git --no-optional-locks status --porcelain --untracked-files=normal)
test -z "$dirty"
unset PYTHONHOME
export PYTHONNOUSERSITE=1 PYTHONPATH=. TSW_REPOSITORY_ROOT="$PWD"
export TSW_HOST_BINDINGS_PATH="$PWD/.tiny-swarm-world/wsl-host-binding/host-bindings.json"
exec .tiny-swarm-world/install-venv/bin/python -B -c '
import sys
from modules.tsw_windows_wsl import stages, workspace
stages.qualify(sys.argv[1])
workspace.verify_packages()
print(stages.installation_state(sys.argv[1])[0])
' "$2"
"""


def handoff(lab, stage, phase):
    # Match the entire canonical Get-TswCheckpointRecord, including field types.
    expected = dict(Version=1, Distro=GUEST, Registration=lab.get("registration"),
                    LinuxUser=lab.cfg["user"], Repository=lab.cfg["repository"],
                    Revision=lab.cfg["candidate"], Stage=stage, Phase=phase)
    path = lab.state / f"{GUEST}.{stage}.json"
    require(path.resolve(strict=True) == path and path.stat().st_size <= 8192)
    require(path.read_bytes() == json.dumps(expected, ensure_ascii=False, separators=(",", ":")).encode())


def decision(lab, phase):
    lab.owned()
    handoff(lab, "prepare", "returned")
    handoff(lab, "install", phase)
    repo = lab.cfg["repository"]
    state = read(["wsl.exe", "-d", GUEST, "-u", lab.cfg["user"], "--cd", repo,
                  "--exec", "/bin/sh", "-c", _PROBE, "tsw-resume", repo, lab.cfg["candidate"]])
    lab.owned()
    handoff(lab, "install", phase)
    require(state in ("absent", "committed", "recover", "complete-marker"))
    return state


def resume_installation(lab):
    require(lab.cfg["track"] == "platform" and lab.cfg.get("resume_pre_intent") is True
            and lab.cfg.get("guest_prerequisites") == "operator"
            and lab.cfg.get("portainer_auth") == "internal-test" and lab.cfg.get("disposable_guest") is True)

    def inspect(label, phase):
        config, approval, folder = approved_context("act-session", lab.folder.name, lab.plan)
        require(approval == lab.approval and config == lab.cfg and folder == lab.folder)
        state = decision(lab, phase)
        lab.put("resume-" + label, state)
        return state

    def invoke(switch):
        result = command([*lab.setup, switch], timeout=3600, interactive=True,
                         cwd=Path(lab.setup_script).parent)
        lab.put("resume" + switch, result.returncode)
        require(result.returncode == 0)

    state = inspect("initial", "started")
    if state == "absent":
        # Restarting WSL can regenerate /etc/hosts. RC3 prompts for each change.
        invoke("-PrepareLinux")
        require(inspect("prepared", "started") == "absent")
        invoke("-PreviewLinux")
        require(inspect("rechecked", "started") == "absent")
        invoke("-Install")
        require(inspect("installed", "returned") == "committed")
    else:
        require(state == "committed")
    invoke("-Resume")
    require(inspect("verified", "returned") == "committed")
