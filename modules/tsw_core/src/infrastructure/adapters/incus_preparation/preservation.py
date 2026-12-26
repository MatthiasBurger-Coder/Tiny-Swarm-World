"""Reject drift beyond an approved resource creation's own observable effects."""
from __future__ import annotations

import json
from typing import Any
from tiny_swarm_world.application.ports.incus_preparation import IncusPreparationFailure
from tiny_swarm_world.domain.incus_preparation import IncusAction
from tiny_swarm_world.infrastructure.adapters.incus_preparation import runtime


def normalized(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    # New profiles legitimately add references to existing pools and bridges.
    return sorted(({key: value for key, value in item.items() if key != "used_by"}
                   for item in items), key=lambda item: item["name"])


def stable_links(links: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Address lifetimes and bridge GC countdowns do not change approved topology."""
    observed = [{**link, "addr_info": [{key: value for key, value in address.items()
                                      if key not in {"valid_life_time", "preferred_life_time"}}
                                     for address in link.get("addr_info", [])]}
                for link in links]
    for link in observed:
        info = link.get("linkinfo")
        if isinstance(info, dict) and info.get("info_kind") == "bridge":
            data = info.get("info_data")
            if isinstance(data, dict):
                link["linkinfo"] = {**info, "info_data": {key: value for key, value in data.items()
                                                       if key != "gc_timer"}}
    return observed


def _local_dir_version(drivers: list[Any]) -> str | None:
    versions = []
    for driver in drivers:
        if not isinstance(driver, dict):
            return None
        if set(driver) == {"Name", "Version", "Remote"}:
            driver = {key.lower(): value for key, value in driver.items()}
        if set(driver) != {"name", "version", "remote"} or type(driver["remote"]) is not bool:
            return None
        if not all(isinstance(driver[k], str) and driver[k] for k in ("name", "version")):
            return None
        if driver["name"] == "dir":
            versions.append(None if driver["remote"] else driver["version"])
    return versions[0] if len(versions) == 1 else None


def _first_dir_activation(before: dict[str, Any], action: IncusAction,
                          pools: list[dict[str, Any]], server: Any) -> bool:
    """Incus advertises the first active driver and may move it to the front."""
    if action.kind != "storage-pools" or before["inventory"]["storage-pools"] or len(pools) != 1:
        return False
    pool = pools[0]
    if (pool.get("name") != action.name or pool.get("status") != "Created"
            or pool.get("driver") != "dir" or json.loads(action.payload).get("driver") != "dir"):
        return False
    old = before["server"]["environment"]
    new = server.get("environment") if isinstance(server, dict) else None
    if not isinstance(new, dict) or old.get("storage") != "" or old.get("storage_version") != "":
        return False
    original = old.get("storage_supported_drivers")
    current = new.get("storage_supported_drivers")
    if not isinstance(original, list) or not isinstance(current, list):
        return False
    version = _local_dir_version(original)
    if not version or _driver_records(original) != _driver_records(current):
        return False
    expected = dict(old, storage="dir", storage_version=version, storage_supported_drivers=current)
    return json.dumps(dict(before["server"], environment=expected), sort_keys=True) == json.dumps(server, sort_keys=True)


def _driver_records(drivers: list[Any]) -> list[str]:
    return sorted(json.dumps(item, sort_keys=True) for item in drivers)


async def preserved_inventory(before: dict[str, Any], action: IncusAction) -> dict[str, Any]:
    inventory = {kind: runtime.named_resources(await runtime.query(f"/1.0/{kind}?recursion=1&project=default"), kind)
                 for kind in ("storage-pools", "networks", "profiles", "instances")}
    for kind, items in inventory.items():
        remaining = [item for item in items if not (kind == action.kind and item.get("name") == action.name)]
        if normalized(remaining) != normalized(before["inventory"][kind]):
            raise IncusPreparationFailure("Unrelated Incus resources changed during apply; review a fresh plan before continuing.")
    server = await runtime.query("/1.0")
    if server != before["server"] and not _first_dir_activation(before, action, inventory["storage-pools"], server):
        raise IncusPreparationFailure("Incus server configuration changed during apply; review a fresh plan.")
    routes = await runtime.json_command(("ip", "-j", "-4", "route", "show", "table", "all"))
    links = await runtime.json_command(("ip", "-j", "address", "show"))
    allowed_bridge = action.name if action.kind == "networks" else None
    old_routes = sorted(json.dumps(item, sort_keys=True) for item in before["routes"])
    current_routes = sorted(json.dumps(item, sort_keys=True) for item in routes if allowed_bridge is None or item.get("dev") != allowed_bridge)
    old_links = sorted(json.dumps(item, sort_keys=True) for item in before["links"])
    current_links = sorted(json.dumps(item, sort_keys=True) for item in stable_links(links) if allowed_bridge is None or item.get("ifname") != allowed_bridge)
    if current_routes != old_routes or current_links != old_links:
        raise IncusPreparationFailure("Host networking changed during apply; review a fresh plan.")
    return inventory
