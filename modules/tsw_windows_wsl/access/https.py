"""Private WSL gateway relay. Install as a systemd unit in a dedicated NAT guest."""
import asyncio
import ipaddress
import json
import os
from pathlib import Path
import pwd
import socket
import subprocess
import sys

TABLE = "tsw566_n26_https"
HANDLE = Path("/run/tsw566-n26-https/table")
SO_ORIGINAL_DST = 80
PORT = 54443


def read(*command):
    return subprocess.check_output(command, text=True, timeout=5)


def table_handle():
    tables = json.loads(read("/usr/sbin/nft", "-j", "-a", "list", "tables"))["nftables"]
    return next((str(t["table"]["handle"]) for t in tables
                 if t.get("table", {}).get("name") == TABLE and t["table"]["family"] == "ip"), None)


def addresses():
    route, = json.loads(read("/usr/sbin/ip", "-j", "-4", "route", "show", "default"))
    link, = json.loads(read("/usr/sbin/ip", "-j", "-4", "address", "show", "dev", "eth0"))
    addr, = [a for a in link["addr_info"] if a["scope"] == "global"]
    gateway = ipaddress.IPv4Address(route["gateway"])
    guest = ipaddress.IPv4Interface(f"{addr['local']}/{addr['prefixlen']}")
    if route["dev"] != "eth0" or gateway == guest.ip or gateway not in guest.network:
        raise RuntimeError("Unexpected WSL NAT topology")
    return str(guest.ip), str(gateway)


def rules(guest, gateway):
    return f"""create table ip {TABLE}
add chain ip {TABLE} ingress {{ type nat hook prerouting priority dstnat - 5; policy accept; }}
add rule ip {TABLE} ingress iifname "eth0" ip saddr {gateway} ip daddr {guest} tcp dport 443 counter redirect to :{PORT}
add chain ip {TABLE} guard {{ type filter hook input priority filter - 5; policy accept; }}
add rule ip {TABLE} guard ip daddr {guest} tcp dport {PORT} iifname "eth0" ip saddr {gateway} ct status dnat ct original proto-dst 443 accept
add rule ip {TABLE} guard ip daddr {guest} tcp dport {PORT} drop
"""


def allowed(peer, original, guest, gateway):
    return (peer == gateway and len(original) == 16 and int.from_bytes(original[2:4], "big") == 443
            and socket.inet_ntoa(original[4:8]) == guest)


async def pump(reader, writer):
    while chunk := await asyncio.wait_for(reader.read(65536), 300):
        writer.write(chunk)
        await asyncio.wait_for(writer.drain(), 60)
    writer.write_eof()


async def serve(sock, guest, gateway):
    async def relay(reader, writer):
        upstream = None
        try:
            original = writer.get_extra_info("socket").getsockopt(socket.SOL_IP, SO_ORIGINAL_DST, 16)
            if not allowed(writer.get_extra_info("peername")[0], original, guest, gateway):
                return
            response, upstream = await asyncio.wait_for(asyncio.open_connection("127.0.0.1", 443), 4)
            async with asyncio.TaskGroup() as group:
                group.create_task(pump(reader, upstream))
                group.create_task(pump(response, writer))
        except* OSError:
            pass
        finally:
            if upstream:
                upstream.close()
            writer.close()

    async with await asyncio.start_server(relay, sock=sock) as server:
        await server.serve_forever()


def main():
    if sys.argv[1:] == ["stop"]:
        if HANDLE.exists():
            ref = HANDLE.read_text()
            if ref.isdigit() and table_handle() == ref:
                read("/usr/sbin/nft", "delete", "table", "ip", "handle", ref)
        return
    guest, gateway = addresses()
    if table_handle() is not None or HANDLE.exists():
        raise RuntimeError("Existing relay table or ownership record")
    with socket.socket() as sock:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        sock.bind((guest, PORT))
        subprocess.run(["/usr/sbin/nft", "-f", "-"], input=rules(guest, gateway),
                       text=True, check=True, timeout=5)
        ref = table_handle()
        if not ref or not ref.isdigit():
            raise RuntimeError("Cannot establish table ownership")
        HANDLE.write_text(ref)
        user = pwd.getpwnam("nobody")
        os.setgroups([])
        os.setgid(user.pw_gid)
        os.setuid(user.pw_uid)
        asyncio.run(serve(sock, guest, gateway))


if __name__ == "__main__":
    main()
