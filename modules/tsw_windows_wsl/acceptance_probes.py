"""Passive Docker inventory and authenticated data checks for the WSL lab."""
from __future__ import annotations

import hashlib
import json
import os
import re
import socket
import ssl
from http.client import HTTPSConnection

from .acceptance_windows import GUEST, read


def docker(user, *args):
    return read(["wsl.exe", "-d", GUEST, "-u", user, "--exec",
                 "incus", "exec", "swarm-manager", "--", "docker", *args])


def cluster(config):
    user = config["user"]
    nodes = docker(user, "node", "ls", "--format", "{{.Status}} {{.Availability}}").splitlines()
    services = docker(user, "service", "ls", "--format", "{{.Name}} {{.Replicas}}")
    total = 0
    attached = True
    seen = set()
    for line in services.splitlines():
        name, ratio = line.split()
        ready, desired = map(int, ratio.split("/"))
        if ready != desired or desired < 1:
            raise ValueError("replicas unavailable")
        seen.add(name)
        total += ready
        tasks = docker(user, "service", "ps", name, "--filter", "desired-state=running",
                       "--no-trunc", "--quiet").splitlines()
        if len(tasks) != desired:
            raise ValueError("task count mismatch")
        for task in json.loads(docker(user, "inspect", "--type", "task", *tasks)):
            attached &= task["Status"]["State"] == "running" and bool(task.get("NetworksAttachments"))
    return {"nodes": sorted(nodes) == ["Ready Active"] * 3,
            "replicas": total == config["replicas"] and seen == set(config["services"]),
            "networks": attached and total > 0}


def request(probe, auth):
    host = probe["name"]
    if not re.fullmatch("[a-z0-9-]+", host) or not probe["path"].startswith("/"):
        raise ValueError("invalid API target")
    if {r[4][0] for r in socket.getaddrinfo(host + ".tsw.local", 443)} != {"127.0.0.1"}:
        raise ValueError("unexpected API route")
    client = HTTPSConnection(host + ".tsw.local", timeout=15, context=ssl.create_default_context())
    try:
        headers = {probe["header"]: os.environ[probe["env"]]} if auth else {}
        client.request("GET", probe["path"], headers=headers)
        response = client.getresponse()
        return response.status, response.read(1048577)
    finally:
        client.close()


def api_data(config):
    for probe in config["apis"]:
        if request(probe, False)[0] not in (401, 403):
            return False
        code, data = request(probe, True)
        if code != 200 or len(data) > 1048576 or hashlib.sha256(data).hexdigest() != probe["sha256"]:
            return False
    return bool(config["apis"])
