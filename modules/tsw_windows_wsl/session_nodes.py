"""Opt-in session start of already committed, checkpoint-bound nodes."""
import asyncio
import os
from pathlib import Path
import subprocess
import sys

from . import stages
from .access import nodes


def node_unit_ready() -> bool:
    """Only the enrolled systemd unit owns cold start on the current platform."""
    unit = "tsw566-n26-nodes.service"
    output = subprocess.check_output(
        ["/usr/bin/systemctl", "show", unit, "--property",
         "LoadState,UnitFileState,FragmentPath,DropInPaths,ActiveState,SubState,Result,Job"],
        text=True, timeout=5, stdin=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )
    fields = dict(line.split("=", 1) for line in output.splitlines())
    state = fields["ActiveState"], fields["SubState"]
    # First enrollment precedes issuer setup. Only observe the running installation.
    if fields["LoadState"] == "not-found" and state == ("inactive", "dead") and not os.path.lexists(nodes.PINS):
        return True
    if (fields["LoadState"] != "loaded" or fields["UnitFileState"] != "enabled"
            or fields["FragmentPath"] != f"/etc/systemd/system/{unit}" or fields["DropInPaths"]):
        raise ValueError("Unexpected node unit")
    if state == ("active", "exited") and fields["Result"] == "success":
        return True
    if state[0] == "activating" or (state == ("inactive", "dead") and fields["Job"]):
        return False
    raise ValueError("Node startup failed")


async def await_node_unit():
    async with asyncio.timeout(360):
        while not await asyncio.to_thread(node_unit_ready):
            await asyncio.sleep(2)


async def start_nodes(service, checkpoint, matrix):
    from tiny_swarm_world.application.services.installation_profile import observe, require_running, require_stopped
    from tiny_swarm_world.application.services.profile_setup import require_workers_running

    intent = checkpoint.intent
    started = set()
    for _ in range(len(intent.workers) + 2):
        observed = await observe(service, intent, matrix)
        workers = {worker.node_name: worker for worker in observed.workers}
        if (not checkpoint.instance_uuid or observed.instance_uuid != checkpoint.instance_uuid
                or workers.keys() != checkpoint.worker_uuids.keys()
                or any(worker.state not in {"running", "stopped"} or not worker.instance_uuid
                       or worker.instance_uuid != checkpoint.worker_uuids[name]
                       for name, worker in workers.items())):
            raise ValueError("Node identity changed")
        if observed.instance_state == "stopped":
            require_stopped(observed)
            target = intent.node_name
        else:
            require_running(observed)
            target = next((name for name, worker in workers.items() if worker.state == "stopped"), None)
            if target is None:
                require_workers_running(checkpoint, observed)
                return
        if target in started or await observe(service, intent, matrix) != observed:
            raise ValueError("Node observation changed")
        started.add(target)
        if target == intent.node_name:
            await service.runtime.start_instance(intent)
        else:
            await service.runtime.start_worker(intent, target)
    raise ValueError("Node startup incomplete")


async def main(revision: str, distro: str, installation: str = "", correlation: str = "",
               service_digest: str = "", logon: str = "", *, check_only: bool = False) -> None:
    stages.qualify(revision)
    stages.workspace.verify_packages()
    from tiny_swarm_world.application.services.installation_profile import InstallationProfileService, admitted_matrix
    from tiny_swarm_world.domain.preflight import LiveConsent
    from tiny_swarm_world.infrastructure.adapters.clients.lxc.command.node_command import AsyncLxcNodeCommandRunner
    from tiny_swarm_world.infrastructure.adapters.clients.lxc.profile.lifecycle import IncusProfileLifecycleRuntime
    from tiny_swarm_world.infrastructure.adapters.repositories.incus_profile_capability_repository import IncusProfileCapabilityRepository
    from . import recovery, session_link
    from .session_observer import SessionObservationRunner

    helper = Path.cwd()
    if bool(installation) != bool(correlation):
        raise ValueError("Incomplete session link")
    root = Path(installation) if installation else helper
    platform = bool(installation) and root == helper
    if platform and (revision == session_link.LEGACY_REVISION or distro != os.environ["WSL_DISTRO_NAME"]):
        raise ValueError("Invalid platform session")
    if installation and not platform:
        session_link.qualify_installation(root, distro)
    if platform:
        await await_node_unit()
        stages.qualify(revision)
    lock = recovery.JsonInstallationOperationLock(root)
    journal = recovery.JsonProfileLifecycleJournal(root)
    with lock.exclusive("platform") as lease, journal.exclusive(lease):
        if installation:
            controller = revision if platform else session_link.LEGACY_REVISION
            checkpoint, _ = session_link.linked_creation(root, lease, correlation, controller=controller)
        else:
            state, checkpoint = recovery.inspect_creation(root, revision)
            if state != "committed":
                raise ValueError("Committed installation required")
        capabilities = IncusProfileCapabilityRepository(helper)
        runner = SessionObservationRunner(AsyncLxcNodeCommandRunner(), distro)
        runtime = IncusProfileLifecycleRuntime(runner, capabilities=capabilities)
        service = InstallationProfileService(capabilities, runtime.for_operation(lease, checkpoint.intent),
                                             journal, recovery.JsonManifestRepository(journal.path.with_name("manifest.json")), lock)
        matrix = admitted_matrix(capabilities, LiveConsent(True, confirmed=True))
        if service_digest or platform:
            from .session_services import Manager, reconcile
            from tiny_swarm_world.application.services.installation_profile import observe, require_running
            from tiny_swarm_world.application.services.profile_setup import require_workers_running
            observed = await observe(service, checkpoint.intent, matrix)
            require_running(observed)
            require_workers_running(checkpoint, observed)
            if not installation or observed.instance_uuid != checkpoint.instance_uuid:
                raise ValueError("Unverified installation")
            if not service_digest:
                return
            async with asyncio.timeout(60 if check_only else 420):
                await reconcile(Manager(checkpoint, lease, platform=platform), service_digest, logon, check_only=check_only)
        else:
            await start_nodes(service, checkpoint, matrix)


if __name__ == "__main__":
    from .session_services import ObservationTimeout

    try:
        if len(sys.argv) not in (5, 7, 10) or sys.argv[3:5] != ["--approve-session-start", "--approve-root-observations"]:
            raise ValueError("Explicit opt-in required")
        mode = sys.argv.pop(7) if len(sys.argv) == 10 else None
        if mode not in (None, "--approve-service-recovery", "--check-services"):
            raise ValueError("Service approval missing")
        if not all(sys.argv[5:]):
            raise ValueError("Empty session link")
        asyncio.run(main(sys.argv[1], sys.argv[2], *sys.argv[5:], check_only=mode == "--check-services"))
    except ObservationTimeout as error:
        sys.exit({"initial": 41, "second": 42, "before-claim": 43, "final": 44}[str(error)])
    except (OSError, RuntimeError, ValueError, KeyError, subprocess.SubprocessError):
        sys.exit("Session start blocked. Inspect ownership, WSL owner observations and node readiness.")
