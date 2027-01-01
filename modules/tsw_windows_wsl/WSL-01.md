# WSL-01 manual baseline · 2026-12-20

**Deferred** for [#566](https://github.com/MatthiasBurger-Coder/Tiny-Swarm-World/issues/566).
This run provides the manual reference for #562. It cannot authorize #567.
A fresh guest shared its network with the existing Ubuntu distribution.
The native preparation guard rejected the existing control bridge. Installer
preflight separately reported an unprepared Windows bridge.

## Inputs

- [Pinned guide](https://github.com/MatthiasBurger-Coder/Tiny-Swarm-World/blob/017bd7e1078e0ca082cbdc5b617846d661dde89e/documentation/handbook/03-user-guide/user_guide/installation.adoc#wsl2-installation)
  and [archive hashes, initial attempt and acceptance procedure](../../documentation/handbook/07-evidence-release/evidence/issue-566-wsl-feasibility.md).
- Classic `2ef397375a320d1e248b2a2efe495d4960cbc329` in a detached Linux
  checkout at `~/Classic`. Git status was clean before and after the run.
- External binding `f57d30553475b1ab415429359e0e712ea7a0950a`.
  All four extracted files matched the reviewed SHA-256 values.
  From the checkout root in each session, export
  `TSW_HOST_BINDINGS_PATH="$PWD/.tiny-swarm-world/wsl-host-binding/host-bindings.json"`.
- Windows 11 Pro 26200.10253, WSL 3.0.5.0, 344 GiB free on C before setup.
  No existing Windows bridge service, portproxy rules or TCP 80/443 listeners
  observed on recheck. Existing Ubuntu remained running.
- Fresh WSL2 Ubuntu 24.04.5 LTS, x86_64 kernel
  `6.18.58.1-microsoft-standard-WSL2`, NAT, eight CPUs, 21,011 MiB RAM,
  6,144 MiB swap, 955 GiB free on root. PID 1 was systemd. The system was
  degraded with `getty@tty1.service` failed. Incus later reported active.

## Operator log

Times use CET. Preparation refers to
`./modules/tsw_native_linux/boostrap/prepare_linux.sh` from Classic.

| Time | Action and result |
|---|---|
| 05:58 | Ran `wsl --install Ubuntu-24.04 --name TSW566 --no-launch --web-download` over SSH. Exit 0. |
| 06:00 | Started the guest, created a sudo-capable test user, cloned Classic, checked out the pin and extracted the guide's archive. First dry run exited 1 because sudo validation was missing. |
| 06:01 | Retried interactively with `sudo -v`. Dry run exited 2 with missing packages and Python environment. Approved APT refresh and reviewed candidates in preparation. |
| 06:02 | Approved dnsmasq-base, the earlier Ubuntu Incus package, iptables, jq, nftables and python3-venv. Packages installed. Approved Python preparation, which exited 1 without a usable environment. |
| 06:03 | Confirmed missing `tiny_swarm_world`. Followed the guide's venv fallback with both hashed lockfiles and editable install, exit 0. Dry run exited 2 requesting Incus startup. Approved daemon start. |
| 06:04 | Approved Incus group access. Preparation exited 3 requesting login. Logged out and back in, reactivated the venv and exported the same manifest. Dry run exited 2 with `Incompatible bridge configuration`. |
| 06:04 | Ran only the diagnostic `./install.sh --preflight` at the installer boundary. Exit 1, `Windows <-> WSL bridge is not prepared; rerun Windows preparation.` No bridge replacement, network repair or installer execution followed. |

## Reproduce and retest

Run these read-only commands for each distribution under its own Incus daemon.

```powershell
foreach ($d in 'Ubuntu','TSW566') {
    wsl.exe -d $d -u root -- readlink /proc/self/ns/net
    wsl.exe -d $d -u root -- cat /sys/class/net/incusbr0/ifindex
    wsl.exe -d $d -u root -- incus network show incusbr0
}
```

Both reported namespace `net:[4026531833]` and interface index 3.
Only Ubuntu reported `managed: true`. TSW566 reported `managed: false`
and an empty configuration. Classic selects `incusbr0` for control traffic.
Its [bridge guard](https://github.com/MatthiasBurger-Coder/Tiny-Swarm-World/blob/2ef397375a320d1e248b2a2efe495d4960cbc329/modules/tsw_core/src/infrastructure/adapters/incus_preparation/resources.py#L95-L101)
requires a managed, created bridge with suitable addressing and NAT.

Repeat on a disposable Windows host with no competing Incus owner. Confirm
the control interface is absent before provisioning or belongs to the test
daemon and satisfies the guard. Repeat the pinned stages with the same archive.
Require successful preparation and installer preflight before installation.

Nested Docker, three-node Swarm traffic, replicas, Windows DNS, trusted HTTPS,
logins, persistent test data and isolated restart checks were skipped.
The group login did not restart WSL. The guest and its installed packages
remain available for inspection.

## Guard repair on the same host · 2026-12-20 CET

The following work supersedes the first run's bridge observations. It tests
the two guards on a repaired fixture. Clean-host qualification remains open.

| Time | Intervention and observation |
|---|---|
| 06:13–06:14 | Started the test daemon after guest startup. A temporary Python profile hook observed the actual `verify_bridge` input and `_windows_wsl_bridge_guard` return without changing their results. Dry run rejected unmanaged `incusbr0` with empty status and no configured IPv4 or NAT (2). Installer preflight returned `state_missing` with no state file (1). Removed the hook. |
| 06:15–06:17 | With explicit consent, saved the original Ubuntu network as YAML and API JSON in a root-only backup. Verified both SHA-256 checksums. Rechecked identical configuration, zero instances, no users, no attached links and only a gateway lease. Released only the unused network through the owning Incus API. Confirmed interface absence. |
| 06:18–06:19 | Native preparation reported partial storage creation (4). Inventory confirmed a created default directory pool. Repeated the dry run and applied the remaining native plan. TSW566 now managed the created bridge with NAT and both profiles. Ubuntu saw it as unmanaged. |
| 06:19–06:21 | The earlier Ubuntu build omitted the project from the network API. The firewall owner check requires `default`. Saved resource definitions and upgraded only the test guest using the [signed Zabbly stable channel](https://github.com/zabbly/incus) after fingerprint verification and APT simulation. Incus 7.8 (`1:7.8-ubuntu24.04-202612181622`) returned the required project. |
| 06:21 | Set the external JSON binding's `distro` to `TSW566` and `listenAddress` to `127.0.0.1` for local access. Effective config SHA-256 `47a466755519fbbd327a9d9748aea45e06b0fa0ab04ab8cc76f618603eeff794`. Other archive members unchanged. Reviewed and approved the native network plan. |

Never recreate a saved bridge while another daemon owns its interface.
Rollback requires a free name, a verified backup and separate review of
dependent profiles, workloads and Windows routes.

At 06:28 the network stage returned 124 during `windows:install`.
A fresh dry run returned 2 and listed only Windows installation. The
[archived service registration](https://github.com/MatthiasBurger-Coder/Tiny-Swarm-World/blob/f57d30553475b1ab415429359e0e712ea7a0950a/modules/tsw_windows_wsl/bootstrap/tws-wsl-bridge.ps1#L2732-L2744)
requests an interactive credential for the distribution owner. SSH did
not provide a usable credential dialog. The Windows service and readiness
file were still absent at timeout.

## Resume from the Windows console

Sign in to the test PC as the Windows owner of `TSW566`. Open the guest
from that desktop as the same Linux test user used for preparation. From
the pinned checkout run:

```bash
cd ~/Classic
export TSW_HOST_BINDINGS_PATH="$PWD/.tiny-swarm-world/wsl-host-binding/host-bindings.json"
sudo -v
./modules/tsw_native_linux/boostrap/prepare_linux.sh
```

Review the Windows registration action and enter the distribution owner's
Windows credential directly into the dialog. Record the preparation result,
then run `./install.sh --preflight` from the same shell. Continue to deployment
only after both commands succeed.

## SSH registration follow-up · 2026-12-20 UTC

The existing Windows owner account registered the reviewed bridge through an
interactive SSH terminal. PowerShell 7 accepted the protected password
prompt. The Windows service runs with Windows PowerShell 5.1.

- Default PowerShell 7 and Windows PowerShell sorted the same bundle file
  names differently. The service rejected the resulting bundle ID and the
  install rolled back before readiness.
- Launching PowerShell 7 with process-local
  `DOTNET_SYSTEM_GLOBALIZATION_USENLS=1` aligned ordering. Its default JSON
  date conversion still disagreed with the heartbeat reader. A probe
  reproduced the parse failure for the typed date and succeeded with the
  original string. The install rolled back and left 24 forwards, matching
  firewall rules and one hosts block. The exact resources matched this run's
  configuration and were removed before retry.
- The final launch combined the process-local sort setting with
  `$PSDefaultParameterValues['ConvertFrom-Json:DateKind'] = 'String'`.
  The archived registration returned successfully. A separate inventory
  using Windows PowerShell 5.1 verified `bridge_ready`, `routing_ready` and
  `agent_ready`, with zero blockers and no pending action. The service
  reported a ready heartbeat with the installed bundle identity.
- Classic `./install.sh --preflight` returned `0` on the same clean pin
  `2ef397375a320d1e248b2a2efe495d4960cbc329`. The bound assets and loopback
  listener were checked against the reviewed configuration before installing.

No additional credential file was created on the test PC. The evidence
omits credential values. The two compatibility settings applied only to
the SSH installer process. The
historical SSH timeout still lacks phase markers. This follow-up resolves
the current bridge and installer preflight boundary. Deployment, endpoint
logins, persistent test data and WSL restart remain open.

## Classic setup admission · 2026-12-20 UTC

**No-go for the tested combination.** The pinned Classic checkout and the
repaired Ubuntu 24.04.5 WSL2 fixture with Incus `7.8/7.8` reached the live
installer. `./install.sh --preflight` returned 0 before both attempts.
The deployment command was
`./install.sh --headless --non-interactive-live-approval` with the reviewed
bridge binding and `TSW_LXC_ALLOW_PRIVILEGED_SWARM_INGRESS=1`.

| UTC evidence directory | Result |
| --- | --- |
| `20261220T160519959350Z` | Setup exit 1. Protected-state validation rejected the group-writable checkout directory. |
| `20261220T160613752549Z` | Setup exit 1, `selection_admission_blocked`, zero setup phases. Message `Incus 7.8 is not qualified for scoped setup.` |

Between attempts, verified checkout ownership and changed only the checkout
directory mode from `0775` to `0755`. Classic stayed at
`2ef397375a320d1e248b2a2efe495d4960cbc329` with clean Git status. Post-failure
inventory found zero managed Incus instances.

Classic's [capability matrix](https://github.com/MatthiasBurger-Coder/Tiny-Swarm-World/blob/2ef397375a320d1e248b2a2efe495d4960cbc329/modules/tsw_core/infra/config/incus-profile-capabilities.json)
admits `7.8/7.8` only on native Linux. The other admitted pair, `6.0.5/6.0.5`,
was absent from the guest's configured APT sources and from the verified
Zabbly Ubuntu 24.04 amd64 LTS index, which listed two builds of 6.0.7.
The LTS index signature and package-index digest were verified without
changing APT configuration. Retest on a fresh fixture with an authenticated
admitted build and record the Incus prepare and setup results. The
qualification matrix and guards were left intact.

Nested Docker, three-node Swarm traffic, replica counts, Windows service
access and logins, persisted test data and isolated WSL restart were skipped
after setup admission failed.

## Ubuntu 26.04.1 / Incus 6.0.5 retest · 2026-12-20 UTC

**No-go for the pinned Classic setup on this WSL2 fixture.** Administrator
access on the Windows PC provisioned a fresh separate `TSW566-N26` guest.
It used systemd, NAT, x86_64 kernel
`6.18.58.1-microsoft-standard-WSL2`, eight CPUs, 21,011 MiB RAM,
6,144 MiB swap and 955 GiB guest capacity available at baseline.
`incus`, `incus-base` and `incus-client` were installed as `6.0.5-8`
from the authenticated Ubuntu archive. Both runtime versions read
`6.0.5`. The hash-locked Python environment used 3.14.4.

The Classic checkout remained clean at
`2ef397375a320d1e248b2a2efe495d4960cbc329`. The four external bridge inputs
matched the reviewed archive before the ignored config was set to
`TSW566-N26` and loopback. Effective bridge config SHA-256
`78bed166be8423294a730833148ac45654aaa68531a8d049fd132329948d6c84`.
The supported local `TSW_INFRA_ROOT` override selected a distinct control
bridge `tsw566n26br` and nonoverlapping subnet. Provider config SHA-256
`4dbd1797d3195e402f934d11ee3ba715ecfed02a2c749c20e7d208137b17c0e1`.
The local `ubuntu-24.04` image alias matched upstream fingerprint
`637f32184878c59cd7f8f0066aa12c23793266389f206c30115ea1db837e37f3`.

| Step | Result |
| --- | --- |
| Default Incus network plan | Blocked because the shared WSL network exposes the earlier fixture's control bridge. Reviewed a separate bridge through the supported local configuration. |
| Incus setup | Started the daemon, activated group membership with a fresh login, confirmed the default pool after a partial create result, and applied the remaining scoped bridge/profile plan. |
| Network ownership | Paused the earlier empty `TSW566` Incus service and socket with operator consent. Removed the exact unreferenced empty nftables set left by that daemon after checking deletion with nftables and comparing all 13 active rules before and after. Neither distribution was removed. |
| Native network preparation | Exit 0. Evidence `20261220T172211921327Z.json`. The existing Windows bridge was retargeted to `TSW566-N26`. |
| Windows read-back | Service Running, fresh ready heartbeat, installed bundle and actual WSL address matched, 24 loopback mappings. Existing Ubuntu remained running. |
| `./install.sh --preflight` | Exit 0. |
| Headless setup | Exit 1 before deployment with `selection_admission_blocked`. The read-only listener probe returned 0 in the authenticated terminal and 1 in a detached process. |
| Public interactive setup and recovery | The authenticated direct CLI created a protected scoped profile intent. The retained intent was resumed using the documented recovery path and the protected internal-test credential catalog. Setup then blocked in `host prepare` before `platform init`. |
| Read-only host adapter verification | Host detected as `wsl2`, result `BLOCKED`, message `Host environment is not supported for this operation.` The pinned composition registered only `native_linux`. |

The [pinned host preparation composition](https://github.com/MatthiasBurger-Coder/Tiny-Swarm-World/blob/2ef397375a320d1e248b2a2efe495d4960cbc329/modules/tsw_core/src/infrastructure/composition_platform.py)
and [host adapter lookup](https://github.com/MatthiasBurger-Coder/Tiny-Swarm-World/blob/2ef397375a320d1e248b2a2efe495d4960cbc329/modules/tsw_core/src/application/services/platform/host/prepare_host.py)
explain the WSL setup boundary. The original intent checkpoint was retained
and no Incus instances were present. The bridge and native network checks
remained successful. Swarm and deployed-service Windows DNS, HTTPS and
authentication, persisted data, and restart were skipped. The tested pin
requires an explicitly scoped WSL setup change before a complete retest.

## Separate experimental candidate · 2026-12-20 UTC

The [experimental entry](README.md#experimental-host-verification) ran on
the same N26 guest in a separate checkout. The detached test-only revision
`cb0cf1d020c9ffd4a517d719023d9eeb77975f20` adds setup injection, the
experimental host and initial tests to `2ef39737`. The original Classic
checkout and its retained intent stayed intact. The test PC was shared.
These results cannot qualify the original revision or authorize #567.

| UTC window | Operation and result |
|---|---|
| 18:29–18:33 | Kept N26 running while the Windows agent recovered from degraded to ready. Installed the candidate editable in a separate Python environment. Copied the reviewed external binding and isolated provider configuration. Both experimental host checks succeeded independently. |
| 18:33–18:34 | Corrected the new private state directory to mode 0700. Recovery with a copy of the old intent stopped at source admission while the candidate was dirty. The revision check also requires the original controller commit. Preserved the copy outside the active journal. Created a clean test-only revision and started a fresh service-access operation using the protected test environment, authenticated terminal, loopback proxy and approved privileged ingress. |
| 18:34–18:36 | Setup progress recorded SUCCESS for host prepare and verify before platform init. Incus started the manager and both workers. Platform reconciliation completed. |
| 18:36–18:40 | Docker 28.5.2 active in all three instances. Swarm reported one leader and two workers, all Ready and Active. All six directed ICMP checks succeeded on node interfaces and again between Portainer agent network namespaces on the service_access_link overlay. Windows resolved all 16 managed names to loopback. Portainer agent 3/3 and server 1/1. |
| 18:40–19:00 | Nexus reached 1/1. Artifact preparation and verification completed. Deployment apply exited 1 with failed_to_apply. Windows curl with default trust returned 35 for nine HTTPS routes. The Windows 443 proxy targeted the WSL eth0 address. Incus listened only on guest loopback. Using the generated CA and the same service-access hostname, curl returned HTTP 200 on loopback and exit 7 on the eth0 address. |
| 19:01–19:03 | Repeated the experimental command with --recover at the same clean revision and configuration. Both host phases again succeeded. Deployment apply stopped at deployment:infisical-sync, exit 1. Bootstrap evidence reported already_bootstrapped. The cause of the sync failure is unresolved. The original intent copy and the candidate journal remain separate. |

The candidate's `.tiny-swarm-world/evidence/verification_results.json`
classified `platform:expose:wsl-socat` as `socat_missing_skipped`. No
forwarder was present. A ready Windows service cannot compensate for a
missing listener on the target address. No wildcard listener or CA import
was added. Local HTTPS with the selected CA returned 200 for service-access,
Infisical, Portainer and Nexus. Windows end-to-end TLS and login acceptance
remain blocked. Nine Swarm services had their requested replicas in the
partial deployment. Deployment verification, final platform verification,
restart and persistence remain unverified. Keep #566 deferred.

## N26 recovery and forwarding

On 2026-12-20 at 20:52 UTC the approved distribution and all three nodes
were stopped. After matching node UUIDs to the operation, the operator
session started N26 and the three Incus instances. Autostart was false.
The three Swarm members returned to Ready/Active and all nine previously
deployed services regained their replicas. This was manual recovery.

The guest's port 443 accepted loopback traffic only. A transient systemd
unit named `tsw566-n26-https` used an extracted Ubuntu socat package outside
PATH, bound only to the current guest eth0 IPv4 and allowed only the Windows
gateway address as a /32. It forwarded TCP 443 to loopback 443. The unit
expires after four hours or at distribution shutdown. The bridge mappings
were unchanged. Windows Python with the SHA-256 checked public CA and
hostname verification returned HTTP 200 for service-access, Infisical,
Nexus and Portainer. Traefik challenged the unauthenticated request with 401.
Default Schannel trust failed. CurrentUser import returned 0x80070032 over SSH.

Authenticated Infisical project and secret reads succeeded. A read-only
replay with the checkpoint's selected services, the vault snapshot and a
store adapter prohibiting writes stopped after 15 entries. Supplying the
three missing external Traefik references verified all 18 entries. All three
referenced Docker secrets existed. No credential values were recorded.

The additional listener blocked scoped setup admission. After stopping
only that unit, recovery on the original clean candidate with process-local
defaults passed admission and host verification, then failed at manager
init. The retained operation was recoverable with previous stage completed.
An independent observation without the relay matched instance UUIDs, base
profiles, preservation, effective routes and listeners. Its observation
digest differed from the checkpoint. No journal rewrite or reset was made.
The relay was restarted for the separate Windows HTTPS test. Full setup,
default Windows trust and restart acceptance remain open.

### Scoped profile recovery experiment — 2026-12-20 UTC

The orchestrator, Windows and WSL reviewers agreed to preserve the original
checkpoint and keep the HTTPS relay outside the scoped listener inventory.
On the physical test PC, the operator experiment started the three
UUID-bound nodes, recorded a read-only observation, stopped the workers
and manager cleanly, terminated only the test distribution and started
the same nodes again. All three returned Ready and all nine existing
services reached their requested replica counts.
The Windows bridge was running and TCP 443 had a listener. With the
temporary relay absent, the Windows Portainer HTTPS probe returned curl
exit 35 without an HTTP response. This does not isolate a CA failure.

After startup settled, the manager inventory differed in `last_used_at`
and `volatile.eth0.host_name` in both configuration views. The full
observation digest changed. The new optional `recovery_sha256` matched.
It binds the proven endpoints and remaining resource data. Every read
still verifies live process ownership. Explicit recovery of a completed,
uncommitted profile with no pending action requires matching manager and
worker identities, running state and two equivalent fresh observations
before updating a changed full digest under the journal lease.

The QA checkout exercised admission and advancement against live Incus
with a memory-only journal seeded from the pre-restart measurement.
The profile reached `completed`. The original checkpoint lacks the
additional digest and failed admission with `observation_changed` before
any journal write. Its controller revision and retained deployment remain
unchanged. A fresh installation with the updated controller still needs
end-to-end qualification, including Windows access after restart.

### N26 HTTPS and distribution restart — 2026-12-20 UTC

The test PC's Windows TCP 443 target matched the guest eth0 address.
With the nodes running, Portainer returned 200 on guest loopback with
the verified CA. Guest eth0 refused the connection and the Windows
client using that CA received a connection reset.

The following changes are local to the physical test fixture. They are
outside the Classic installer and the archived Windows bridge.

- The enabled `tsw566-n26-https.service` requires
  `tsw566-n26-nodes.service`. The latter checks all three pinned Incus
  UUIDs and installation and operation markers before starting stopped
  nodes. It checks the Incus loopback listener. Incus autostart settings
  and the retained journal were left intact.
- A dedicated nftables table `ip tsw566_n26_https` redirects only TCP 443
  from the Windows gateway on eth0 to guest port 54443. A restricted
  relay checks the original destination and forwards to loopback 443.
  Windows direct access to 54443 failed as intended. Stopping the relay
  removed its table. The bridge's 443 mapping remained unchanged.
- With operator approval the public test CA was added to the Windows
  machine root store after verifying its SHA-256 digest and self-signature.
  Windows .NET returned 200 for Portainer, Nexus, Infisical and service-access
  with normal certificate validation. Unauthenticated Traefik returned 401.
  Windows curl reported `CRYPT_E_NO_REVOCATION_CHECK`. The leaf had no
  CRL distribution point or OCSP URL. No revocation policy was changed.

At 23:19 UTC after a second distribution restart, both units started
automatically. Three Swarm nodes returned Ready and all nine services
reached desired replicas. Incus listener ownership and the recovery
digest still matched. Nexus and Infisical initially returned 502 during
startup. Once startup settled, a repeat Windows .NET probe returned
200 for all four service endpoints and 401 for Traefik. Replica counts
alone do not establish HTTPS readiness. The test kept a WSL session
open. Windows reboot, idle shutdown, authenticated logins and persistent
application data were outside this check.

To retire this test-only setup, stop and disable the HTTPS unit first.
Confirm the dedicated table is absent, then retire the two units and
matching scripts in `/usr/local/lib` after checking their ownership.
Remove only the matching test CA after checking its recorded fingerprint
and whether other installations still depend on it.

### Windows certificate revocation check — 2026-12-20 UTC

At 23:23 UTC the Windows test account built the Portainer chain with
online revocation checking enabled for every certificate except the root.
Only the leaf returned `RevocationStatusUnknown`. The two-element chain
contained the approved machine root and no intermediate. The leaf SHA-256
matched the certificate served by Traefik for the Portainer host name
and the managed guest certificate. The .NET Framework probe process
reported `CheckCertificateRevocationList=false` by default. Its successful
HTTP result therefore did not verify revocation.

The managed issuer signs one leaf when creating a fresh TLS state and
reuses complete state. It retains no issuance or revocation database.
Absence of such a database does not establish an empty revocation history.

The operator confirmed exclusive use of this test CA for N26, no key
sharing, no earlier CRLs and no revocations. The guest verified the
issuer and the managed leaf against the observed Windows chain. At
23:25 UTC it issued complete CRL number 1 with no revoked serials and
verified the signature and the leaf with OpenSSL. Only the public CRL
was transferred. The CA key remained in WSL. The signing operation
created `revocation/ledger.json`, `1.crl` and `1.pem` under the managed
Traefik TLS state, with the two CRL files in the same revocation directory.

Windows imported the CRL into the test account's `CurrentUser\CA` store
and verified its SHA-256 digest on readback. The server certificate,
machine root and revocation policy were unchanged. Windows curl 8.23.0
with Schannel returned HTTP 200 on all four public service routes and
401 on unauthenticated Traefik. After restarting only the distribution,
the online chain check passed for the same two fingerprints at 23:26 UTC.
After Nexus and Infisical finished starting, Windows curl with user
configuration disabled reproduced the four 200 responses and one 401.
All five requests returned process exit code zero with revocation checks enabled.
An independent disposable OpenSSL fixture accepted a valid leaf and
rejected the same leaf after revocation. This negative test did not use
the Windows store or the live CA.

At 23:35 UTC the operator requested the longest useful validity for this
fixture. CRL 2 replaced CRL 1 in the test user's store after signature
and digest verification. Its next update is 2036-12-17 18:58:46 UTC,
when the test CA expires. The server certificate still expires on
2029-03-24. The Windows chain check passed after removal of CRL 1.

On any revocation, immediately issue and distribute a replacement with
the updated ledger and an incremented CRL number. Verify the new list
and remove the superseded one by its exact fingerprint. No automatic
refresh is installed. Other users and clean installations require
separate provisioning.

## Script verification on the existing fixture

The [operator procedure](../../documentation/handbook/04-operations/manuals/wsl2-service-access.md)
separates the original manual repair from the new Windows module scripts.
In an isolated QA checkout on the same guest, the binding helper staged
the four pinned files in temporary state. A second run verified the same
bytes. The guest public export verified the live loopback leaf and current
CRL. The Windows script in check mode confirmed the existing trust entries,
the online chain, the portproxy target, denial of direct relay access and
the expected four 200 responses and one 401.

The protected deployment, its original journal and the earlier manually
installed units were preserved. Fresh unit installation, first trust
import via the new scripts and a clean full deployment remain unverified
as an integrated live sequence. Do not copy the QA checkout's state or
use its revision to resume the retained operation.

## WSL module dispatch check · 2026-12-21 UTC

The N26 distribution was stopped. After starting only N26, the Windows
bridge reported 24 matching loopback mappings. During startup Windows
clients saw TLS errors, then temporary 502 responses from Nexus and
Infisical. At 00:59:57 UTC, default-trust HTTPS returned 200 for Portainer,
Nexus, Infisical and service-access, and the expected 401 for Traefik.

An isolated source snapshot based on
`15181ed1c2178753881136989c96dd8c006617b6` plus the WSL module entry changes
used a separate editable Python environment and the reviewed N26 binding.
The [module check](README.md#experimental-host-verification) reported
`wsl2`, `SUCCESS` and `bridge_verified`. Direct calls to the WSL host
service's prepare and verify methods returned the same result under one
check ID with no changes. With the binding variable removed, both setup
and recovery stopped at verification before invoking the mocked setup CLI.
No new installation intent was created.

This checks dispatch on an existing fixture. It does not qualify a clean
deployment, change the Classic decision or resolve the original recovery
trace gap. Preserve the existing operations on their original revisions.

## Separate Clean installation · 2026-12-21 UTC

The physical Windows 11 PC (build 26200) hosted a separate WSL2 Ubuntu
26.04.1 guest. The release image SHA-256 was
`48d56724b5c8e60f24893e83e73bbb58c60b3ca22fba3da977075420acd54104`.
The guest used Incus 6.0.5, the same Ubuntu 24.04 image fingerprint as
N26 and an independent provider configuration with control bridge
`tsw566cleanbr`. The Windows bridge was explicitly retargeted to Clean.
The three N26 instance UUIDs and installation and operation IDs matched
before controlled shutdown. The default Ubuntu distribution stayed running.

The local test-only commit `5121e61c40532eb2b6ef56598f2c1cc32d3f062a`
was built on `15181ed1c2178753881136989c96dd8c006617b6` with the WSL
entry and session helper. It is local to the Clean checkout. The installer
used a fresh protected test catalog, an editable environment with locked
dependencies, the loopback proxy and approved privileged ingress.

| UTC | Observed result |
|---|---|
| 01:12–01:13 | Storage creation reported partial. Read-back confirmed the default directory pool. A fresh preview and application completed the remaining Incus bridge and profile steps. |
| 01:19–01:21 | Network preparation, installer preflight and module check succeeded. The live setup recorded WSL2 and SUCCESS for both host phases under the same check ID. |
| 01:24–01:30 | Docker 28.5.2 on all three nodes, one leader and two workers Ready/Active. Six directed ICMP checks passed on node interfaces and six in the Portainer agent overlay namespaces. |
| 01:41:51 | After artifact verification, deployment apply stopped with LifecycleStateError. The first run did not capture the failing guard. The checkpoint was completed, uncommitted and had no pending action. |
| 01:42–01:48 | Reauthenticated sudo and used the module with `--recover` on the same revision and configuration. Deployment apply, deployment verify and platform verify completed. Exit 0, installation committed, no pending action. The retry does not establish that sudo had expired. |
| 01:49 | All 20 replicas across 18 long-running services were up. The separate Pulsar Manager bootstrap task completed. Guest TLS-authenticated API reads passed for Portainer, Nexus, Jenkins, SonarQube, Infisical, Pulsar Manager and Pulsar Admin. |

This run required recovery. It does not qualify unattended installation,
the original unmodified Classic revision or a dedicated Windows host.

The Windows side of the earlier N26 run showed repeated guest shutdowns.
With a foreground WSL session held open by an unprivileged sleep process,
the guest stayed running for all nine samples over 150 seconds. The five
HTTPS routes returned their expected codes in all 45 requests. Bridge
readiness alone had been insufficient to predict application readiness.

### Clean restart before relay installation

The first restart used manual node recovery. All three Incus instances
had autostart disabled. Their UUIDs and installation and operation IDs
matched the checkpoint before shutdown and after restarting only Clean.
After starting the manager and both workers, the WSL module check passed.
At 01:53:37 UTC both sets of six directed ICMP checks passed, all 20
replicas were running and the Pulsar Manager bootstrap had exit code 0.
Nexus, Infisical and SonarQube still returned 502 during warmup.
By 01:55 UTC all seven authenticated guest checks passed again. The same
34 hosted Docker assets in Nexus produced the same digest of their
sorted IDs, paths and SHA-256 metadata before and after the restart.
This compares metadata and does not re-download every image layer.

### Return to N26

The Clean relay preview verified the new issuer and ownership pins. No
first CRL was issued for Clean and no new root was installed on Windows.
Windows HTTPS for Clean remains unverified. After matching the checkpoint
identities, both workers and the manager were stopped before pausing Clean.
The guest and its installation data were retained.

At 01:57 UTC the original N26 Windows bridge configuration hash matched
again. All 24 mappings matched the guest. Four standard-trust Windows
requests returned 200 and Traefik returned 401 after warmup. The Windows
session task required a follow-up correction to compare account SIDs
because Task Scheduler returned a shortened account name. Repeating
`-Apply` preserved one unprivileged session process. The temporary
foreground hold was then removed.

From 01:58:39 to 02:01:08 UTC, seven Windows samples without guest
commands showed N26 running, the same task start time and 24 matching
mappings. All 35 HTTPS responses matched expectations. One sample showed
the bridge temporarily not ready without an HTTPS failure. No Windows
logout or reboot was performed to test the next logon trigger.
