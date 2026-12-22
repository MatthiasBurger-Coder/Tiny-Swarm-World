"""Prepare post-deployment service access for one dedicated WSL2 NAT distribution."""
import argparse
import json
import os
from pathlib import Path
import re
import socket
import subprocess
import sys
import time

HERE = Path(__file__).resolve().parent
if __package__:
    from . import workspace
    from .access import authority, binding, https, nodes, require
else:
    sys.path.insert(0, str(HERE))
    import workspace
    from access_runtime import PYTHON, SITE

    if Path(sys.executable) != PYTHON or not sys.flags.isolated or not sys.dont_write_bytecode:
        sys.exit("Use the protected access_runtime.py launcher")
    from access import authority, binding, https, nodes, require

    require(Path(authority.cryptography.__file__).resolve().is_relative_to(SITE)
            and authority.cryptography.__version__ == "51.0.1", "Unexpected WSL cryptography package")


def check_guest_dns():
    for service in ("portainer", "nexus", "infisical", "service-access", "traefik"):
        name = f"{service}.tsw.local"
        try:
            records = socket.getaddrinfo(name, 443, type=socket.SOCK_STREAM)
        except socket.gaierror as error:
            raise ValueError(f"Guest DNS lookup failed for {name}") from error
        require({record[4][0] for record in records} == {"127.0.0.1"}, f"Unexpected guest DNS for {name}")


def export_when_ready(tls, expected):
    """A WSL launch can precede both node startup and the HTTPS listener."""
    for attempt in range(31):
        try:
            return authority.public_bundle(tls, expected)
        except (ConnectionRefusedError, ConnectionResetError, TimeoutError):
            if attempt == 30:
                raise
            time.sleep(3)


def pinned(cp, rows):
    intent = cp["intent"]
    ids = {intent["node_name"]: cp["instance_uuid"], **cp["worker_uuids"]}
    require(cp["schema_version"] == 1 and cp["stage"] == "completed" and cp["pending_action"] is None,
            "Incomplete profile checkpoint. Resolve lifecycle state first")
    require(set(ids) == nodes.NAMES and len(set(ids.values())) == 3 and all(ids.values())
            and https.PORT not in intent["catalog_ports"] and 443 in intent["catalog_ports"],
            "Unexpected node identities or catalog ports")
    require(all(row["status"] == "Running" for row in rows), "Require running nodes on first setup")
    pins = nodes.identities(rows)
    require(set(pins) == nodes.NAMES, "Unexpected Incus project")
    for name, tags in pins.items():
        require(tags["volatile.uuid"] == ids[name] and all(tags.values())
                and all(tags["user.tiny_swarm_world." + field] == intent["profile"][field]
                        for field in ("installation_id", "operation_id")), "Foreign node or changed UUID")
    return pins


def original_checkout(cp):
    git = ["/usr/bin/git", "--no-optional-locks"]
    revision = subprocess.check_output([*git, "rev-parse", "HEAD"], text=True, timeout=10).strip()
    require(revision == cp["intent"]["profile"]["controller_revision"],
            "Use the original installation revision")
    require(not subprocess.check_output([*git, "status", "--porcelain"], timeout=20),
            "Use a clean checkout before invoking the privileged installer")


def run(args):
    require(os.geteuid() != 0 and args.distro == os.environ.get("WSL_DISTRO_NAME")
            and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]*", args.distro)
            and "wsl2" in Path("/proc/sys/kernel/osrelease").read_text().lower()
            and Path("/proc/1/comm").read_text().strip() == "systemd", "Select the exact WSL2 systemd guest as its owner")
    require(Path.cwd().resolve() == HERE.parents[1], "Run from the reviewed checkout root")
    if args.apply:
        workspace.check_state(Path.cwd())
        workspace.probe(Path.cwd())
    if args.prepare_binding:
        require(not args.export and not args.initialize_crl, "Separate binding from TLS provisioning")
        print(binding.prepare(Path.cwd(), args.distro, args.apply))
        return
    require(re.fullmatch("[a-f0-9]{64}", args.ca_sha256), "Expected lowercase CA SHA-256 without separators")
    require(not args.initialize_crl or args.apply, "First CRL requires --apply")
    require(not any(os.environ.get(key) for key in ("TSW_TRAEFIK_CA_CERT_PATH", "TSW_TRAEFIK_TLS_CERT_PATH",
                "TSW_TRAEFIK_TLS_KEY_PATH", "TSW_TRAEFIK_CA_KEY_PATH")), "External issuer requires separate provisioning")
    tls = args.tls_root or workspace.tls_root()
    if args.apply:
        workspace.check_tls(tls)
    guest, gateway = https.addresses()
    if args.export:
        check_guest_dns()
        bundle = export_when_ready(tls, args.ca_sha256)
        print(json.dumps(dict(bundle, guest=guest, gateway=gateway, distro=args.distro)))
        return
    checkpoint = Path(".tiny-swarm-world/installation/profile-operation.json")
    require(not checkpoint.is_symlink() and checkpoint.resolve() == Path.cwd() / checkpoint
            and checkpoint.is_file() and checkpoint.stat().st_nlink == 1 and checkpoint.stat().st_size <= 1048576
            and checkpoint.stat().st_uid == os.getuid() and checkpoint.stat().st_mode & 0o777 == 0o600,
            "Unsafe installation checkpoint")
    cp = json.loads(checkpoint.read_text())
    original_checkout(cp)
    pins = pinned(cp, nodes.inventory())
    ca, leaf = authority.certificates(tls, args.ca_sha256)
    print(f"Guest {guest}, gateway {gateway}, leaf {authority.digest(leaf)}", flush=True)
    if os.path.lexists(tls / "revocation"):
        authority.public_bundle(tls, args.ca_sha256)
    elif not args.apply:
        print("Missing CRL. Review issuer history before --initialize-crl.")
    else:
        require(args.initialize_crl, "Initial issuer attestation required")
    subprocess.run(["/usr/bin/sudo", "-v"], check=True)
    command = ["/usr/bin/sudo", "-n", "--", "/usr/bin/python3", "-I", "-B", str(HERE / "access/install_units.py")]
    subprocess.run([*command, "check"], input=json.dumps(pins), text=True, check=True)
    if args.apply:
        bundle = authority.public_bundle(tls, args.ca_sha256, args.initialize_crl)
        print(f"CRL SHA-256 {bundle['crl_sha256']} next update {bundle['expires']}", flush=True)
        subprocess.run([*command, "apply"], input=json.dumps(pins), text=True, check=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--distro", required=True)
    parser.add_argument("--prepare-binding", action="store_true", help="Check or stage the reviewed guest binding")
    parser.add_argument("--ca-sha256", default="")
    parser.add_argument("--tls-root", type=Path)
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--apply", action="store_true", help="Install or reuse the verified test guest units")
    modes.add_argument("--export", action="store_true", help="Read verified public certificate and CRL for Windows")
    parser.add_argument("--initialize-crl", action="store_true",
                        help="I attest exclusive test CA custody and no prior CRLs or revocations")
    os.umask(0o077)
    try:
        run(parser.parse_args())
    except (ValueError, RuntimeError) as error:
        sys.exit(str(error))
    except Exception as error:
        sys.exit(f"WSL service access blocked ({type(error).__name__}). Check prerequisites and ownership.")


if __name__ == "__main__":
    main()
