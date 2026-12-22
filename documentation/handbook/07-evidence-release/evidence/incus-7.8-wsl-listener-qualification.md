# Incus 7.8 listener qualification on Ubuntu 24.04 WSL2

On 2026-12-22, the [#571](https://github.com/MatthiasBurger-Coder/Tiny-Swarm-World/issues/571)
trial verified the scoped manager profile listener on a dedicated Ubuntu
24.04 x86_64 WSL2 guest. The exact client and server both reported 7.8.
This result covers an isolated local daemon. System package activation,
Swarm, Windows HTTPS, trust, and restart require separate evidence.

## Inputs and isolation

- [WSL fixture](../../../../modules/tsw_windows_wsl/qualification/incus_78_listener_fixture.sh)
  at isolated source revision `77324695eb7874fdf5a8bbd9193107e80f04fcfa`,
  SHA-256 `2e411d0bb2daa4d337fab859377a49d376577decd8c47acb0004fde5dfee7c6f`.
  The checked-in file and digest permit replay without the local Git object.
- Verified the signing key against [Zabbly's published fingerprint](https://github.com/zabbly/incus),
  the signed stable Noble index and the 49 package digests. The amd64 Packages
  SHA-256 was `bdd8d0d36ba59714eca655094777d03ac7d6fcdb81900a09f793cbe08144b00c`.
  The fixture pins the three Incus archives at `1:7.8-ubuntu24.04-202612181622`.
- Used the [native trial's Alpine image](incus-7.8-native-listener-qualification.md)
  from the Linux Containers Alpine 3.21 amd64 default build `20261107_13:00`.
  The fixture checks the combined fingerprint and the source of the
  [production process probe](../../../../modules/tsw_core/src/infrastructure/adapters/network_preparation/trusted_process.py).

## Reproduction on an authorized disposable guest

Require an inactive guest daemon, a new root-owned 0700 directory directly
under `/root`, and an approved private network and mount namespace. Record
shared routes, listeners, firewall and Windows bridge ownership before and
after. Keep raw observations private.

Place the reviewed fixture, `trusted_process.py`, `incus.tar.xz` and
`rootfs.squashfs` in that directory. Use an isolated APT configuration
and download the exact trio plus jq and dependencies into `debs/`.
Validate every archive against the signed indexes before extraction. Use
`dpkg-deb -x` into a fresh `packages/` in archive name order. Keep the
verified archive ledger and ensure the extracted tree remains root-owned.
No maintainer scripts run. Stop if inputs are unavailable or differ.

From that directory run as root with approval for this fixture only.

```bash
systemd-run --quiet --wait --pipe --collect \
  -p PrivateNetwork=yes -p PrivateMounts=yes -p PrivateUsers=no \
  -p RuntimeMaxSec=255 -p TimeoutStopSec=15 --working-directory="$PWD" \
  /bin/bash "$PWD/incus_78_listener_fixture.sh"
```

Inspect the new private trial directory. Require exit 0 and a final PASS.
Verify process cleanup independently even after failure. Compare the shared
inventory with the original snapshot, allowing traffic counters to advance.

## Observations

Earlier attempts exposed mapped-root traversal restrictions, a missing
Alpine httpd applet and a 20-second stop timeout. The successful run used
private tmpfs, the daemon's normal creation mask, a one-request responder
in the manager's network namespace and a 90-second stop allowance.

At 11:54:34 UTC the fixture completed successfully. Only the running
instance exposed a watched socket, a single IPv4 listener on
`127.0.0.1:61578`. The process probe verified credentials, executable and
namespace relationships. HTTP returned the expected one-time value.
The listener was absent from the shared namespace. The stopped instance
retained its UUID. Removing the instance and profile restored the original
six inventories and both routing tables. Independent review confirmed
the proof, no remaining trial processes and unchanged shared firewall rules.

The same fixture passed again at 11:59:05 UTC. The original enumeration of
Windows port filters had unstable ordering. Comparing by identity before
and after the repeat confirmed all 24 TCP filters were unchanged. Windows
service identity, mappings, hosts, scheduled task, bundle and trusted roots
also matched. No Windows bridge transition took place.
