"""Passive Docker inventory and authenticated data checks for the WSL lab."""
from __future__ import annotations

import hashlib
import json
import os
import re
import socket
import ssl
from collections import Counter
from http.client import HTTPSConnection

from .acceptance_windows import GUEST, read, site_login


def docker(user, *args):
    return read(["wsl.exe", "-d", GUEST, "-u", user, "--exec",
                 "incus", "exec", "swarm-manager", "--", "docker", *args])


def check_bootstrap(user, name, ratio):
    if ratio != "0/1":
        raise ValueError("bootstrap not settled")
    ids = docker(user, "service", "ps", name, "--no-trunc", "--quiet").splitlines()
    if not ids or len(set(ids)) != len(ids):
        raise ValueError("invalid bootstrap history")
    tasks = json.loads(docker(user, "inspect", "--type", "task", *ids))
    if len(tasks) != len(ids) or {task["ID"] for task in tasks} != set(ids):
        raise ValueError("incomplete bootstrap history")
    # A retry may supersede an earlier completion. Never infer recency from list order.
    for task in tasks:
        if (task["Slot"] != 1 or task["DesiredState"] != "shutdown"
                or task["Status"]["State"] not in ("complete", "failed", "rejected", "shutdown")
                or not re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d{1,9})?Z", task["CreatedAt"])):
            raise ValueError("unsettled bootstrap history")
    latest = max(task["CreatedAt"][:-1] for task in tasks)
    current = [task for task in tasks if task["CreatedAt"][:-1] == latest]
    if len(current) != 1:
        raise ValueError("ambiguous bootstrap history")
    status = current[0]["Status"]
    code = status.get("ContainerStatus", {}).get("ExitCode")
    if status["State"] != "complete" or type(code) is not int or code != 0:
        raise ValueError("bootstrap unsuccessful")


def cluster(config):
    user = config["user"]
    nodes = docker(user, "node", "ls", "--format", "{{.Status}} {{.Availability}}").splitlines()
    services = docker(user, "service", "ls", "--format", "{{.Name}} {{.Replicas}}")
    total = 0
    attached = True
    seen = set()
    expected = {}
    for line in services.splitlines():
        name, ratio = line.split()
        if name in seen or not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_.-]*", name):
            raise ValueError("ambiguous service inventory")
        seen.add(name)
        if name == "pulsar_pulsar-manager-bootstrap":
            check_bootstrap(user, name, ratio)
            continue
        ready, desired = map(int, ratio.split("/"))
        if ready != desired or desired < 1:
            raise ValueError("replicas unavailable")
        expected[name] = desired
        total += ready
    if expected:
        # Service ls truncates IDs. Resolve full IDs by name before batching task queries.
        owners = {}
        inventory = docker(user, "service", "inspect", "--format", "{{.ID}} {{.Spec.Name}}", *expected)
        for line in inventory.splitlines():
            service, name = line.split()
            if service in owners or name in owners.values() or not re.fullmatch("[a-z0-9]{25}", service):
                raise ValueError("ambiguous service identity")
            owners[service] = name
        if set(owners.values()) != set(expected):
            raise ValueError("incomplete service inventory")
        ids = docker(user, "service", "ps", "--filter", "desired-state=running",
                     "--no-trunc", "--quiet", *owners).splitlines()
        if (len(ids) != total or len(set(ids)) != total
                or not all(re.fullmatch("[a-z0-9]{25}", item) for item in ids)):
            raise ValueError("invalid task inventory")
        tasks = json.loads(docker(user, "inspect", "--type", "task", *ids))
        if ({task["ID"] for task in tasks} != set(ids)
                or Counter(task["ServiceID"] for task in tasks) != {sid: expected[n] for sid, n in owners.items()}):
            raise ValueError("task ownership mismatch")
        attached = all(task["Status"]["State"] == "running" and task.get("NetworksAttachments")
                       for task in tasks)
    return {"nodes": sorted(nodes) == ["Ready Active"] * 3,
            "replicas": total == config["replicas"] and seen == set(config["services"]),
            "networks": attached and total > 0}


def api_connection(probe):
    host = probe["name"]
    if not re.fullmatch("[a-z0-9-]+", host) or not probe["path"].startswith("/"):
        raise ValueError("invalid API target")
    if {r[4][0] for r in socket.getaddrinfo(host + ".tsw.local", 443)} != {"127.0.0.1"}:
        raise ValueError("unexpected API route")
    return HTTPSConnection(host + ".tsw.local", timeout=15, context=ssl.create_default_context())


def portainer_token(config, probe):
    if probe["name"] != "portainer" or probe["header"].lower() != "authorization":
        raise ValueError("unexpected test API")
    username, password = site_login(config, config["sites"][0])
    client = api_connection(probe)
    try:
        body = json.dumps({"Username": username, "Password": password})
        client.request("POST", "/api/auth", body, {"Content-Type": "application/json"})
        response = client.getresponse()
        if response.status != 200:
            raise ValueError("Portainer login refused")
        data = response.read(65537)
        if len(data) > 65536:
            raise ValueError("oversized login response")
        token = json.loads(data)["jwt"]
        if not isinstance(token, str) or not re.fullmatch(r"[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+", token):
            raise ValueError("invalid login response")
        return "Bearer " + token
    finally:
        client.close()


def request(probe, auth, *, token=None):
    client = api_connection(probe)
    try:
        headers = {probe["header"]: token if token is not None else os.environ[probe["env"]]} if auth else {}
        client.request("GET", probe["path"], headers=headers)
        response = client.getresponse()
        return response.status, response.read(1048577)
    finally:
        client.close()


def api_data(config):
    for probe in config["apis"]:
        if request(probe, False)[0] not in (401, 403):
            return False
        if "portainer_auth" in config:
            code, data = request(probe, True, token=portainer_token(config, probe))
        else:
            code, data = request(probe, True)
        if code != 200 or len(data) > 1048576 or hashlib.sha256(data).hexdigest() != probe["sha256"]:
            return False
    return bool(config["apis"])
