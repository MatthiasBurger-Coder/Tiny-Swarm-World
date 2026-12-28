"""Bounded recovery of previously enrolled manager tasks."""
import asyncio
from dataclasses import dataclass
from hashlib import sha256
from ipaddress import IPv4Address, IPv4Interface
import json
import os
import re
import subprocess

from . import workspace

SERVICES = ("service-access_service-access-dashboard", "portainer_portainer",
            "swagger_swagger-editor", "swagger_swagger-ui")
PLATFORM_SERVICES = ("nexus_nexus", "traefik_traefik", "swagger_swagger-ui",
                     "service-access_service-access-nginx", "swagger_swagger-nginx", "jenkins_jenkins")
NETWORK = "service_access_link"
MANAGER = "swarm-manager"


class PendingTask(ValueError):
    """Swarm has not yet started a unique task for this service."""


class ObservationTimeout(ValueError):
    """A read-only service snapshot did not converge."""


def require(condition):
    if not condition:
        raise ValueError("Unverified service ownership or attachment")


@dataclass(frozen=True)
class Task:
    task: str
    container: str
    attached: bool


class Manager:
    def __init__(self, checkpoint, lease, *, platform=False):
        require(checkpoint.intent.node_name == MANAGER and checkpoint.instance_uuid)
        self.uuid = str(checkpoint.instance_uuid)
        self.lease = lease
        self.services = PLATFORM_SERVICES if platform else SERVICES

    def command(self, *args, timeout=12):
        self.lease.require_active()
        return subprocess.check_output(
            ["/usr/bin/incus", *args], stdin=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            text=True, timeout=timeout,
        ).strip()

    def docker(self, *args, timeout=12):
        return self.command("exec", MANAGER, "--", "/usr/bin/docker", *args, timeout=timeout)

    def inspect(self, kind, name, template="{{json .}}"):
        args = ("inspect", "--type", kind) if kind in ("task", "container") else (kind, "inspect")
        return json.loads(self.docker(*args, "--format", template, name))

    def identity(self):
        require(self.command("config", "get", MANAGER, "volatile.uuid") == self.uuid)
        node = self.inspect("node", "self")
        require(node["Spec"]["Role"] == "manager" and node["ManagerStatus"]["Leader"] is True
                and node["Status"]["State"] == "ready" and node["Spec"]["Availability"] == "active")
        network = self.inspect("network", NETWORK)
        require(network["Name"] == NETWORK and network["Driver"] == "overlay"
                and network["Scope"] == "swarm" and network["Ingress"] is False)
        return node["ID"], network["Id"]

    def pin(self):
        node, network = self.identity()
        services = {}
        for name in self.services:
            service = self.inspect("service", name)
            spec = service["Spec"]
            template = spec["TaskTemplate"]
            require(spec["Name"] == name and spec["Mode"]["Replicated"]["Replicas"] == 1
                    and spec["Labels"]["com.docker.stack.namespace"] == name.split("_")[0]
                    and [net["Target"] for net in template["Networks"]] == [network]
                    and "node.role == manager" in template["Placement"]["Constraints"]
                    and template["RestartPolicy"]["Condition"] == "any"
                    and (service.get("UpdateStatus") or {}).get("State") in (None, "completed"))
            services[name] = (service["ID"], spec)
        data = json.dumps([self.uuid, node, network, services], sort_keys=True).encode()
        return sha256(data).hexdigest(), node, network, {k: v[0] for k, v in services.items()}

    def observe(self, name, pin):
        _, node, network, services = pin
        service = services[name]
        task_id = self.docker("service", "ps", "-q", "--no-trunc", "--filter", "desired-state=running", service)
        if not task_id:
            raise PendingTask()
        require(re.fullmatch("[a-z0-9]{25}", task_id))
        task = self.inspect("task", task_id)
        require(task["ID"] == task_id and task["ServiceID"] == service and task["NodeID"] == node
                and task["DesiredState"] == "running")
        if task["Status"]["State"] in ("assigned", "accepted", "preparing", "ready", "starting"):
            raise PendingTask()
        require(task["Status"]["State"] == "running"
                and any(n["Network"]["ID"] == network for n in task["NetworksAttachments"]))
        cid = task["Status"]["ContainerStatus"]["ContainerID"]
        require(re.fullmatch("[0-9a-f]{64}", cid))
        meta = self.inspect("container", cid, '[{{json .Id}},{{json .State.Status}},{{json .Config.Labels}},{{json .NetworkSettings.Networks}}]')
        labels = meta[2]
        require(meta[0] == cid and meta[1] == "running"
                and labels["com.docker.swarm.task.id"] == task_id
                and labels["com.docker.swarm.service.id"] == service
                and labels["com.docker.swarm.service.name"] == name)
        require(isinstance(meta[3], dict) and set(meta[3]) == {NETWORK})
        endpoint = meta[3][NETWORK]
        members = self.inspect("network", network, "{{json .Containers}}")
        return Task(task_id, cid, attached(cid, network, endpoint, members))

    def stop(self, cid):
        require(re.fullmatch("[0-9a-f]{64}", cid))
        require(self.docker("stop", "--timeout", "30", cid, timeout=45) == cid)

    def swagger(self):
        cid = self.docker("ps", "--no-trunc", "-q", "--filter",
                          "label=com.docker.swarm.service.name=service-access_service-access-nginx")
        require(re.fullmatch("[0-9a-f]{64}", cid))
        for backend in ("swagger-ui", "swagger-editor"):
            self.docker("exec", cid, "wget", "-q", "-T", "5", "-O", "/dev/null", f"http://tasks.{backend}:8080/")


def attached(cid, network, endpoint, members):
    require(isinstance(members, dict) and members)
    if endpoint["EndpointID"] == "" and endpoint["IPAddress"] == "" and cid not in members:
        require(endpoint["NetworkID"] == network)
        return False
    require(endpoint["NetworkID"] == network)
    member = members[cid]
    require(endpoint["EndpointID"] and endpoint["EndpointID"] == member["EndpointID"]
            and IPv4Address(endpoint["IPAddress"]) == IPv4Interface(member["IPv4Address"]).ip)
    return True


def claim(logon, name):
    require(re.fullmatch(r"[1-9][0-9]*-[1-9][0-9]*", logon) and name in SERVICES + PLATFORM_SERVICES)
    state = workspace.operator_home() / ".tsw-session-attempts"
    state.mkdir(mode=0o700, exist_ok=True)
    workspace.directory(state, private=True)
    path = state / f"session-{logon}-{name}.attempt"
    with path.open("xb") as stream:
        os.fsync(stream.fileno())
    fd = os.open(state, os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


async def reconcile(manager, digest, logon, reserve=claim, sleep=asyncio.sleep, *, check_only=False):
    def pinned():
        pin = manager.pin()
        require(pin[0] == digest)
        return pin

    def snapshot():
        pin = pinned()
        return {name: manager.observe(name, pin) for name in manager.services}

    if check_only:
        tasks = await asyncio.to_thread(snapshot)
        require(all(task.attached for task in tasks.values()))
        await asyncio.to_thread(manager.swagger)
        return

    async def await_snapshot(phase, *, healthy=False):
        for attempt in range(24):
            try:
                tasks = await asyncio.to_thread(snapshot)
                if not healthy or all(t.attached for t in tasks.values()):
                    return tasks
            except (PendingTask, subprocess.SubprocessError):
                pass
            if attempt < 23:
                await sleep(5)
        raise ObservationTimeout(phase)

    first = await await_snapshot("initial")
    await sleep(10)
    second = await await_snapshot("second")
    for name, old in first.items():
        if old.attached or second[name].attached:
            continue
        require(second[name] == old)
        current = await await_snapshot("before-claim")
        if current[name].attached:
            continue
        require(current[name] == old)
        reserve(logon, name)
        require(await asyncio.to_thread(manager.observe, name, await asyncio.to_thread(pinned)) == old)
        # A deadline must never release the installation lease under an active stop.
        stop = asyncio.create_task(asyncio.to_thread(manager.stop, old.container))
        try:
            await asyncio.shield(stop)
        except asyncio.CancelledError:
            await stop
            raise
        for _ in range(12):
            await sleep(5)
            try:
                new = await asyncio.to_thread(manager.observe, name, await asyncio.to_thread(pinned))
            except (PendingTask, subprocess.SubprocessError):
                continue
            if new.task != old.task and new.container != old.container and new.attached:
                break
        else:
            raise ValueError("Replacement unverified")
    await await_snapshot("final", healthy=True)
