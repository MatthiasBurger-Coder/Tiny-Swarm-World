"""Recognize only the installed WSL HTTPS relay. Also embedded in the forwarding guard."""
import inspect
import json

from tiny_swarm_world.application.ports.network_preparation import NetworkPreparationFailure
from tiny_swarm_world.infrastructure.adapters.network_preparation import runtime


def relay_files():
    """Self-contained privileged file read, with no workspace imports."""
    import hashlib
    import stat
    from pathlib import Path

    def protected(name):
        path = Path(name)
        for parent in path.parents:
            info = parent.lstat()
            if info.st_uid or info.st_mode & 0o022 or not stat.S_ISDIR(info.st_mode):
                raise RuntimeError("Unsafe relay directory")
        info = path.lstat()
        if info.st_uid or info.st_mode & 0o022 or not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
            raise RuntimeError("Unsafe relay file")
        return path.read_bytes()

    handle = protected("/run/tsw566-n26-https/table").decode("ascii")
    if stat.S_IMODE(Path("/run/tsw566-n26-https").lstat().st_mode) != 0o700:
        raise RuntimeError("Unexpected relay runtime mode")
    unit = hashlib.sha256(protected("/etc/systemd/system/tsw566-n26-https.service")).hexdigest()
    script = hashlib.sha256(protected("/usr/local/lib/tsw566-n26-https.py")).hexdigest()
    return handle, unit, script


async def observe_relay(read, files):
    import ipaddress

    async def service():
        fields = await read(("systemctl", "show", "tsw566-n26-https.service", "--no-pager",
                             "--property=LoadState,ActiveState,SubState,FragmentPath,DropInPaths,NeedDaemonReload,MainPID,InvocationID"))
        return dict(line.split("=", 1) for line in fields.splitlines())

    async def endpoints():
        route, = json.loads(await read(("/usr/sbin/ip", "-j", "-4", "route", "show", "default")))
        link, = json.loads(await read(("/usr/sbin/ip", "-j", "-4", "address", "show", "dev", "eth0")))
        addr, = [item for item in link["addr_info"] if item["family"] == "inet"]
        gateway = ipaddress.IPv4Address(route["gateway"])
        guest = ipaddress.IPv4Interface(f"{addr['local']}/{addr['prefixlen']}")
        if route["dev"] != "eth0" or gateway == guest.ip or gateway not in guest.network:
            raise RuntimeError("Unexpected relay route")
        return [str(guest.ip), str(gateway)]

    if (await read(("/usr/bin/systemd-detect-virt",))).strip() != "wsl":
        raise RuntimeError("Unexpected relay platform")
    before = await service()
    address = await endpoints()
    handle, unit, script = await files()
    table = json.loads(await read(("nft", "-j", "list", "table", "ip", "tsw566_n26_https")))
    if before != await service() or address != await endpoints():
        raise RuntimeError("Relay changed during inventory")
    return [before, address, handle, unit, script, table]


class WslRelay:
    name = "tsw566_n26_https"
    unit = "6d828d5a854e3d4f819b47c27fefa54ea97263f264c5b92aeed53d8c87c60b9c"
    script = "12487324f48a27e1ebe05ca28729761e93994c79193aa604ef1fa5a63397d4c9"

    @classmethod
    def member(cls, entry):
        return any(isinstance(value, dict) and value.get("name" if key == "table" else "table") == cls.name
                   for key, value in entry.items())

    @classmethod
    def split(cls, snapshot):
        if not isinstance(snapshot, dict) or not isinstance(snapshot.get("nftables"), list):
            raise NetworkPreparationFailure("Incomplete WSL firewall snapshot.")
        relay, other = [], []
        for entry in snapshot["nftables"]:
            if not isinstance(entry, dict) or len(entry) != 1:
                raise NetworkPreparationFailure("Unreadable WSL firewall record.")
            (relay if cls.member(entry) else other).append(entry)
        return relay, {"nftables": other}

    @classmethod
    def expected(cls, guest, gateway):
        def match(left, right, op="=="):
            return {"match": {"op": op, "left": left, "right": right}}

        def field(protocol, name, value):
            return match({"payload": {"protocol": protocol, "field": name}}, value)

        base = {"family": "ip", "table": cls.name}
        interface = match({"meta": {"key": "iifname"}}, "eth0")
        source = field("ip", "saddr", gateway)
        target = field("ip", "daddr", guest)
        listener = [target, field("tcp", "dport", 54443)]
        ingress = [interface, source, target, field("tcp", "dport", 443), {"counter": {}}, {"redirect": {"port": 54443}}]
        allowed = [*listener, interface, source, match({"ct": {"key": "status"}}, "dnat", "in"),
                   match({"ct": {"key": "proto-dst", "dir": "original"}}, 443), {"accept": None}]
        return [
            {"table": {"family": "ip", "name": cls.name}},
            {"chain": {**base, "name": "ingress", "type": "nat", "hook": "prerouting", "prio": -105, "policy": "accept"}},
            {"chain": {**base, "name": "guard", "type": "filter", "hook": "input", "prio": -5, "policy": "accept"}},
            {"rule": {**base, "chain": "ingress", "expr": ingress}},
            {"rule": {**base, "chain": "guard", "expr": allowed}},
            {"rule": {**base, "chain": "guard", "expr": [*listener, {"drop": None}]}},
        ]

    @classmethod
    def verify(cls, entries, proof):
        service, address, handle, unit, script, table = proof
        required = {"LoadState": "loaded", "ActiveState": "active", "SubState": "running",
                    "FragmentPath": "/etc/systemd/system/tsw566-n26-https.service",
                    "DropInPaths": "", "NeedDaemonReload": "no"}
        if (not required.items() <= service.items() or not service.get("InvocationID")
                or not service.get("MainPID", "").isdigit() or int(service["MainPID"]) <= 1
                or (unit, script) != (cls.unit, cls.script)):
            raise NetworkPreparationFailure("Unverified WSL HTTPS relay service.")
        observed, other = cls.split(table)
        if any("metainfo" not in entry for entry in other["nftables"]):
            raise NetworkPreparationFailure("Unexpected WSL HTTPS table inventory.")
        first, second = cls.normalize(entries), cls.normalize(observed)
        if first != second or str(first[0][0]) != handle or first[1] != json.dumps(cls.expected(*address), sort_keys=True):
            raise NetworkPreparationFailure("WSL HTTPS relay ownership or rules changed.")

    @staticmethod
    def normalize(entries):
        rows = json.loads(json.dumps(entries))
        handles = []
        for row in rows:
            value, = row.values()
            ref = value.pop("handle", None)
            if type(ref) is not int or ref < 1:
                raise NetworkPreparationFailure("Invalid WSL HTTPS relay handle.")
            handles.append(ref)
        if len(handles) != 6 or len(set(handles[1:])) != 5:
            raise NetworkPreparationFailure("Incomplete WSL HTTPS relay.")
        try:
            counter = rows[3]["rule"]["expr"][4]["counter"]
            if set(counter) != {"packets", "bytes"} or any(type(n) is not int or n < 0 for n in counter.values()):
                raise ValueError
            counter.clear()
        except (KeyError, IndexError, TypeError, ValueError, AttributeError):
            raise NetworkPreparationFailure("Unexpected WSL HTTPS relay counter.") from None
        return handles, json.dumps(rows, sort_keys=True)


async def _read(args):
    return await (runtime.privileged(args) if args[0] == "nft" else runtime.command(args))


async def _files():
    source = inspect.getsource(relay_files) + "\nimport json\nprint(json.dumps(relay_files()))"
    return json.loads(await runtime.privileged(("python3", "-I", "-S", "-B", "-c", source)))


async def project(snapshot):
    entries, other = WslRelay.split(snapshot)
    if entries:
        try:
            WslRelay.verify(entries, await observe_relay(_read, _files))
        except (ValueError, KeyError, TypeError, AttributeError):
            raise NetworkPreparationFailure("Unreadable WSL HTTPS relay evidence.") from None
    return other
