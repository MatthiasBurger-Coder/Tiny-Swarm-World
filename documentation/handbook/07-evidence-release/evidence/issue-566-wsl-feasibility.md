# WSL-01 technical feasibility and compatibility assessment

[Issue #566](https://github.com/MatthiasBurger-Coder/Tiny-Swarm-World/issues/566)
provides the manual reference for #562. **Decision deferred.** A clean
installation followed by a full restart qualification remains unverified.
This result cannot authorize #567. Use the
[operator checklist](../../04-operations/manuals/wsl2-service-access.md)
and the [later N26 HTTPS evidence](../../../../modules/tsw_windows_wsl/WSL-01.md#n26-https-and-distribution-restart--2026-12-20-utc)
to distinguish the partial deployment from a clean installation.

## First attempt

The operator selected the existing Windows
PC and authorized a fresh, separate WSL2 distribution locally on that PC, with
a stop before changes that would affect existing services. The live attempt
stopped at that boundary (`LIVE_BLOCKED_BEFORE_MUTATION`). The shipped
installer and its preflight were not invoked.

## Candidate and baseline

- Proposed Classic pin: [`2ef397375a320d1e248b2a2efe495d4960cbc329`](https://github.com/MatthiasBurger-Coder/Tiny-Swarm-World/commit/2ef397375a320d1e248b2a2efe495d4960cbc329),
  the last commit before the WSL module brief was imported. The diff through
  reviewed branch revision `5c26f5e8363125cec18097d949015439197e34d6` changes
  four documentation and governance files.
- The [issue-pinned WSL2 guide](https://github.com/MatthiasBurger-Coder/Tiny-Swarm-World/blob/017bd7e1078e0ca082cbdc5b617846d661dde89e/documentation/handbook/03-user-guide/user_guide/installation.adoc#wsl2-installation)
  is identical to the guide at the proposed Classic pin.
- Read-only inventory of the selected Windows PC: Windows 11 Pro build
  26200.10253, WSL 3.0.5.0, 344 GiB free on the Windows system volume and
  administrator access over SSH. Existing Ubuntu WSL2: Ubuntu 26.04.1 LTS,
  x86_64 kernel `6.18.58.1-microsoft-standard-WSL2`, systemd as PID 1, NAT,
  eight logical CPUs, 21,011 MiB RAM, 6,144 MiB swap and 929 GiB reported free
  in the guest root filesystem. Verify backing-volume and guest capacity
  independently for the fresh distribution.
- The selected PC already ran `Ubuntu`, its keepalive task and the
  `TinySwarmWorldWslBridge` service. Existing Windows portproxy listeners
  occupied TCP 80 and 443. The documented bridge binding uses the same fixed
  service name. A separate distribution still shares these Windows resources.
  Operator stop applied before guest creation, service replacement or host
  routing changes. Manual configuration interventions: none.
- [November WSL acceptance](windows-wsl-e2e-20261110.adoc) verified Windows
  reachability and authentication for an existing installation after manual
  repairs on a different candidate. [October isolated restart evidence](issue-363-isolated-wsl-restart-20261003.md)
  verified persistent Jenkins test data after a distribution restart on a
  different candidate. Both retain their original scope.

## External binding review

The [archived manifest](https://github.com/MatthiasBurger-Coder/Tiny-Swarm-World/blob/f57d30553475b1ab415429359e0e712ea7a0950a/host-bindings.json)
binds the script and configuration under `modules/tsw_windows_wsl/bootstrap/`.
Its PowerShell identity glob covers the companion service script. The following
SHA-256 values describe the four archive members before execution.

| File | SHA-256 |
|---|---|
| `host-bindings.json` | `5319e9bafe8dc87986cd15d7a01ffe31b454662daf0f6ea8c6dde277e504ab18` |
| `tws-wsl-bridge.ps1` | `6f0c2a7a5ce2bcefda7eebc99a9849cefcdd518aef7362cf6df3d72d4acf8f49` |
| `tws-wsl-bridge-service.ps1` | `cbb30b1039399a89ca8527d497b6e84bf84f7295b8be2a9b8046b7ffd038a1e5` |
| `tws-wsl-bridge.config.json` | `ecb834709fe580452fbf2652663ceceb80f14d64229311ae4b3a69460fec9f92` |

The archived configuration uses `listenAddress=0.0.0.0` and `distro=auto`.
In auto mode the bridge invokes `wsl.exe` without `-d`. Classic's [network preparation](https://github.com/MatthiasBurger-Coder/Tiny-Swarm-World/blob/2ef397375a320d1e248b2a2efe495d4960cbc329/modules/tsw_core/src/infrastructure/adapters/network_preparation/windows.py)
passes the explicit distribution and observed address. Compare returned
inventory against the intended guest and check `wsl.exe --list --verbose` before
relying on any default selection.
Stop if the selected guest cannot be confirmed or the listener would expose
services outside the disposable environment. Check the Windows service,
`netsh interface portproxy show all` and TCP listeners before retrying.
Require exclusive ownership of the service and intended routes.

## Reproduction with a separate WSL2 distribution

1. Establish an available Windows bridge service, listener and name scope
   for the trial before creating the guest. Record existing host state and
   verify a fresh Ubuntu distribution baseline. Record Windows build, WSL
   version and distro mode, kernel, Ubuntu release, PID 1, WSL network mode,
   CPU, RAM, swap and available disk. Verify Windows administrator and Ubuntu
   sudo access. Report the scope of any qualification on an existing Windows
   host.
2. Clone the trusted repository onto the Ubuntu filesystem and check out the
   proposed Classic pin in detached HEAD. Record `git rev-parse HEAD` and
   `git status --porcelain`. Follow the pinned installation guide for the
   bridge binding and protected operator inputs. Keep generated files,
   credentials and operator inputs out of the tracked source.
3. Run the following stages in the same terminal. Use the guide's archive recipe
   in a fresh directory first. Record each result separately and stop on
   failure or an unexpected host change.

   ```bash
   export TSW_HOST_BINDINGS_PATH="$PWD/.tiny-swarm-world/wsl-host-binding/host-bindings.json"
   ./modules/tsw_native_linux/boostrap/prepare_linux.sh --dry-run
   ```

   Review the dry run before applying preparation.

   ```bash
   sudo -v && ./modules/tsw_native_linux/boostrap/prepare_linux.sh
   ```

   After readiness, run `./install.sh --preflight`. Verify the service-access
   minimums of 16 GiB RAM, eight CPU threads and 150 GiB free disk.
   Run the ordinary Classic installer (`./install.sh`) from the same checkout only after
   preflight passes. If a guard fails, capture the command, phase, exit code
   and sanitized diagnostic and stop at that boundary. Log all manual
   interventions with timestamps and check the tracked worktree again.
4. Run the pinned platform verification. Record systemd, Incus and node
   Docker health, manager leadership, three Ready/Active Swarm members and
   bidirectional traffic between workloads on different nodes over the
   Swarm network. Compare observed replicas and one-shot job states with
   the effective deployment definition.
5. From Windows, verify name resolution to the intended endpoint and HTTPS
   using normal certificate validation. Execute functional login checks for
   every required service with authentication, using the effective service
   inventory to record route and result coverage. Record only sanitized
   outcomes. Create a persistent test object such as a Jenkins build
   artifact with known content and record its identity and content digest.
6. Terminate and restart only the qualification distribution. Record the
   operation, start/stop timestamps and PID 1 identity along with the shared
   kernel boot ID. Run the same runtime,
   replica, Windows DNS, HTTPS and login checks again. Read the persisted
   object through the service and compare identity and digest. Record any
   operator actions needed for recovery before classifying the result.
7. Link the redacted attempt ledger, both sets of results, test-data
   comparison, exact input revisions and reviewed decision. A go requires
   all acceptance checks to pass on the same candidate. Record the failing
   boundary and the basis for any no-go.

## First attempt results

| Check | Result |
|---|---|
| Selected Windows PC and repository inventory | Executed, read-only |
| Host-side isolation check | Blocked by existing bridge service and TCP 80/443 forwards |
| Binding extraction and export in the test guest | Skipped before guest creation |
| Preparation dry run and privileged preparation | Both skipped after isolation check |
| `./install.sh --preflight` | Skipped, no exit code |
| `./install.sh` | Skipped pending successful preflight |
| Incus, nested Docker, cross-node traffic and replicas | Skipped pending clean deployment |
| Windows DNS, trusted HTTPS and authenticated service checks | Skipped pending clean deployment |
| Isolated WSL restart, repeated checks and persistent data | Skipped pending verified baseline and fixture |

## Follow-up cleanup on the selected Windows PC

The operator authorized removal of the existing Tiny Swarm World installation
and its Windows integration while retaining Ubuntu. The installed bridge
uninstaller removed its portproxy mappings, firewall rules, hosts block and
service registration. Its final service-account rights cleanup failed because
the identity could not be resolved. Removal of any residual service logon
right could not be verified.

Targeted cleanup removed the bridge files, keepalive task, matching local CA
trust entries, and the managed Ubuntu forwarding and hosts configuration.
Read-back confirmed the Windows bridge, CA, task, portproxy rules and TCP
80/443 listeners were absent. Ubuntu 26.04.1 remained registered and running
in WSL2. Its Incus inventory contained zero instances and volumes before and
after cleanup. The two unused Swarm profiles were removed. The previous
Windows listener conflict is cleared. Clean installation and restart at that point had
yet to run.

## Follow-up run on 2026-12-20

The [WSL module run log](../../../../modules/tsw_windows_wsl/WSL-01.md)
supersedes the first attempt's skipped preparation and preflight results.
Preparation rejected a shared Incus bridge and installer preflight reported
an unprepared Windows bridge. After the test distribution took ownership of
the Incus bridge and upgraded to Incus 7.8, the remaining preparation stage
was Windows bridge registration. The SSH session provided no usable Windows
credential dialog. The exact operation pending at timeout remains unknown.
This attempt is `LIVE_FAILED_AFTER_MUTATION` at Windows registration. Finish that stage
from an interactive Windows session, then rerun the shipped preflight.
Deployment and restart remain unverified.

### Historical timeout evidence

Windows PowerShell event 400 (record 793875, PID 3652) records the
`TSW566` bridge installation process starting at 05:25:08.530 UTC. The
guest checkpoint `20261220T052818410577Z.json` records `windows:install`
as `PARTIAL` at 05:28:18.411 UTC with exit code 124, seven preceding
actions confirmed and the Windows action uncertain. This places the saved
result at the Classic action boundary. The sources do not distinguish the
action and Windows child deadlines or verify credential prompt entry,
service creation, readiness or rollback. The detailed sanitized extraction
is retained as issue evidence in
`.tiny-swarm/evidence/566/g1-windows-bridge-20261220.md`.

The [SSH registration follow-up](../../../../modules/tsw_windows_wsl/WSL-01.md#ssh-registration-follow-up--2026-12-20-utc)
records a successful bridge registration and Classic installer preflight on
the repaired fixture. This later run leaves the clean-install and restart
decision deferred.

### Classic setup admission result

The [live setup ledger](../../../../modules/tsw_windows_wsl/WSL-01.md#classic-setup-admission--2026-12-20-utc)
records a no-go for the tested Windows 11 / Ubuntu WSL2 / Incus 7.8
combination. Classic passed installer preflight and refused live setup at the
scoped Incus admission gate before any setup phases or node creation. The
matching 6.0.5 client and server needed for the alternate test were absent
from the configured sources and the verified Zabbly Ubuntu 24.04 LTS index.
The project-wide feasibility decision remains open pending an admitted
fixture and full qualification. The attempt does not authorize #567.

### Admitted Incus pair retest

The [Ubuntu 26.04.1 / Incus 6.0.5 retest](../../../../modules/tsw_windows_wsl/WSL-01.md#ubuntu-26041--incus-605-retest--2026-12-20-utc)
passed native preparation, Windows bridge verification and Classic installer
preflight. The authenticated Classic recovery run reached `host prepare`
and stopped. The pinned composition has only a native Linux adapter for this
setup phase. Its read-only verification classified the guest as WSL2 and
returned `BLOCKED`. No managed nodes were created. This is a separate no-go
for completing the pinned Classic setup under WSL2, even with the admitted
Incus pair. Downstream workload and restart acceptance remain open.

### Experimental controller recovery

The [scoped profile recovery experiment](../../../../modules/tsw_windows_wsl/WSL-01.md#scoped-profile-recovery-experiment--2026-12-20-utc)
reproduced observation drift on a real distribution restart. A separate
in-memory journal passed profile recovery with the new digest. The retained
installation remains blocked. This experiment provides no Classic or
Windows end-to-end acceptance.
