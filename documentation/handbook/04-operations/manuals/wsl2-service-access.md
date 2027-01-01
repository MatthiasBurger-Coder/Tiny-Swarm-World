# WSL2 service access on a Windows test PC

**RC11 only.** Use the tagged checkout for all commands below. For the earlier Windows service bridge, use the [previous runbook](https://github.com/MatthiasBurger-Coder/Tiny-Swarm-World/blob/6134a15bb0eb784987be50b715c0612b64d33d5d/documentation/handbook/04-operations/manuals/wsl2-service-access.md). Never mix bridge implementations.

Start with [the Windows mode guide](../../03-user-guide/user_guide/windows-preparation.md).
Use this checklist for **each installation** and after a change of guest,
network, TLS issuer or Windows account. The target is a dedicated Ubuntu
WSL2 distribution in NAT mode on Windows 11. Keep the existing Windows
account that owns the distribution. Use the same ordinary Linux account
throughout. No extra VM is needed.

**Scope.** This procedure uses the [owner-session bridge](https://github.com/MatthiasBurger-Coder/Tiny-Swarm-World/blob/2d61fc2fe489c65f95a70b5241166f3dd2572e8b/documentation/handbook/02-architecture/arc42/09_decisions/adr-windows-wsl-stdio-bridge.adoc).
The Windows module automates binding creation, guest node startup, initial
test CRL issuance, Windows trust and HTTPS checks. Provisioning Ubuntu,
reviewing permissions, preparing the host, deploying services and testing
logins are separate steps. The native installer does not invoke these
helpers. A clean, unattended WSL installation
has not been qualified. Record a blocked step instead of marking it passed.

| Starting point | First action | Continue when |
|---|---|---|
| New guest | [1. Inventory](#1-inventory) then [2. Prepare](#2-prepare) | The exact guest and bridge are admitted |
| Existing deployment | Inventory, then [3. Locate the failed hop](#3-locate-the-failed-hop) | The manager and target belong to this installation |
| Working HTTPS, curl fails | [5. Trust and revocation](#5-trust-and-revocation) | The exact chain passes online validation |
| Repeat run | Check ownership and existing state, then [6. Acceptance](#6-acceptance) | Both runs pass with the same data |
| Changed identity or partial state | [7. Recovery and rollback](#7-recovery-and-rollback) | Original ownership and provenance are resolved |

Use the scripts only from a reviewed checkout. The guest application
step runs a privileged helper from that checkout. Its systemd services
persist across guest restarts. The Windows check invokes the selected
guest after checking that it is running. Keep it active throughout.

### Read-only diagnosis

From a clean Windows checkout, use the same reviewed revision in the running guest.

```powershell
./setup_wsl.ps1 -Diagnose -Distro TSW-Ubuntu -LinuxUser tswoperator -Repository /home/tswoperator/tsw -SanitizedReport
```

Omit `-SanitizedReport` for text. JSON goes to stdout. Neither format
includes operator names, addresses, paths, command output or logs.
Distribution identity is reported as a match against the selected WSL2
registration. Keep the distribution running through dispatch. Windows
can restart it if it stops between the final inventory and guest entry.

| Finding | Next check |
|---|---|
| WSL unavailable | Check the selected registration in `wsl.exe --list --verbose`. Diagnosis skips guest dispatch. |
| Missing or inactive bridge, conflict | Check Node.js, interop, the owner session and all 24 loopback listeners. |
| Preparation or stale checkpoint | Compare checkout, registration and permissions. Preserve the journal and review the interrupted stage. |
| Recovery blocked or node startup | Review the original creation intent, Incus service and existing node identities. Diagnosis never resumes them. |
| Certificate or TLS | Check the chain and revocation in section 5 before changing trust. |
| Warmup | HTTP 502, 503 or 504 can indicate startup. Repeat once ready and investigate persistent failures in section 3. |

Empty access results mean checks were skipped. HTTPS requires verified
bridge evidence and committed Linux state. If the ordinary account cannot
inspect the Incus socket, node health remains unverified. The wrapper can
still check public routes without elevation. A successful
diagnosis on a prepared guest without an installation covers preparation
only. This snapshot cannot authorize recovery or qualify authenticated access.

## Staged installation draft

The [#573 draft](https://github.com/MatthiasBurger-Coder/Tiny-Swarm-World/commit/f19e3506db5af36bb73a4b81a4b1cf9465c167da)
preceded independent testing. See the [RC11 decision and tested guide](../../07-evidence-release/results.md#windows-11-and-wsl2-rc11)
for the exact scope. Choose this wrapper
or the equivalent manual steps below. Run each Linux stage only once.

### Before deploying RC11

- Check Ubuntu package access in the guest and GitHub release API quota before preparing the source. The `tiny-swarm-nexus-cache` mirror serves Docker Hub images only. If APT times out (exit 124), preserve the failed phase and resolve package access before resuming.
- The historical upgrade source could request a Windows account password for service registration. Verify the approved source and service first. Enter it only at the protected Windows prompt. Never supply the Linux sudo password there. The RC11 owner-session bridge needs interactive sign-in and stores no Windows password.
- Choose the [session policy](#keep-the-prepared-guest-active) explicitly. Keepalive alone leaves the bridge offline unless started separately. After reboot, sign in and observe the task, bridge and workloads before intervention. The deliberate mid-upgrade guest stop in #579 used an independent supervisor for one restart. A logon trigger cannot restart a guest during an existing session.

In PowerShell 7.3+, select the operator and the exact checkout staged in
step 1. Host preflight and resource planning can run before the distribution exists. The target dry run validates arguments only.

```powershell
$target = @{
    Distro = 'TSW-Ubuntu'
    LinuxUser = 'tswoperator'
    Repository = '/home/tswoperator/Tiny-Swarm-World'
}
./setup_wsl.ps1 @target -DryRun
```

Complete inventory, workspace staging and the binding procedure in step 2
through `--prepare-binding --apply`. Keep the selected guest running.
From the clean Windows checkout at the same reviewed commit, run
`./setup_wsl.ps1 @target -PreviewLinux`. Inspect any missing prerequisites.
Resolve ownership or path errors before proceeding. After approval, run
`./setup_wsl.ps1 @target -PrepareLinux`. Authenticate at the Linux sudo
prompt and review each Linux package, Incus and network request. After a
group change, sign in again and repeat the preview. After a Windows reboot,
repeat Windows preflight and check the guest and session before continuing.

Confirm the editable environment, image, bridge and protected configuration
from step 2. A new WSL process cannot inherit exports from another Bash
session. The Windows wrapper reads the reviewed
[`wsl.config.json`](https://github.com/MatthiasBurger-Coder/Tiny-Swarm-World/blob/2d61fc2fe489c65f95a70b5241166f3dd2572e8b/modules/tsw_windows_wsl/wsl.config.json).
Its `environment` object accepts only listed non-secret settings. Windows
process values take precedence. Null defaults omit unset values. The wrapper
sets `WSLENV` for that child only. Keep both checkouts on the same clean
revision. Use the operator's private `.tiny-swarm-world/local/live-installation.env`
for supported credential settings (owner-only file mode 0600, directory 0700).
Installation and recovery load credential values, Infisical login email and
Docker secret names for the CLI call. Process values take precedence over
explicit bootstrap overrides and then the operator file. Missing Infisical
credentials stop dispatch before setup. For an absent or blank
`TSW_TRAEFIK_GUI_USERS_HTPASSWD`, this local test path uses the installer's
internal-test dashboard credential. Supply a private override for a custom
login. Invalid nonblank entries stop dispatch. Keep secrets out of arguments and logs.
If the deployment requires extra session-only approvals or overrides,
use the reviewed manual procedure instead. For a prepared guest run

```powershell
./setup_wsl.ps1 @target -Install
```

Review the service-access preflight and installer dry run. Type `yes` only
to authorize live deployment. Refusal exits 130. During interactive
`-Install` and `-Repair`, the guest stage refreshes the terminal's sudo
ticket every two minutes with `sudo -n -v` while the approved CLI runs.
Renewal stops on denial, timeout or CLI exit. It never prompts for a
password or changes sudo policy. The WSL entry checks the
bridge again before setup. On failure retain the original state and follow
[recovery](#7-recovery-and-rollback). Recovery requires separate approval.
After success check HTTPS on Windows loopback port 443 and complete step 6.
After interruption, run `./setup_wsl.ps1 @target -Resume` from the same
revision with the original registration, account and path. Windows reads
the handoff and asks TSW to reconcile the creation journal and manifest.
A committed guest needs no installer run, even when Windows recorded only
`started`. If no intent exists, inspect preparation before selecting
`-Install` again. For pending work, resolve the cause and review
`./setup_wsl.ps1 @target -Repair`. Type `recover` only for the displayed
original setup or commit operation. Other input exits 130. Changed state,
unknown ownership and unsupported profile changes require investigation.
Never edit checkpoints to force a retry. After interrupted provisioning,
repeat inventory and the approved provisioning step with the original
image digest and revision. An unrecorded import requires manual review.
Record both commits, UTC time, stage commands, exit codes and sanitized
verification events. A zero exit alone does not qualify service access.

## 1. Inventory

Before creating a guest, run `./setup_wsl.ps1 -Preflight` from the reviewed
Windows checkout in PowerShell 7.3 or later. Review the
[Windows readiness report](https://github.com/MatthiasBurger-Coder/Tiny-Swarm-World/blob/2d61fc2fe489c65f95a70b5241166f3dd2572e8b/modules/tsw_windows_wsl/README.md#windows-host-preflight-568)
and resolve blockers before continuing. The command displays suggestions
without applying them. Repeat after any approved changes.

Run `./setup_wsl.ps1 -PlanResources` and review the
[Classic resource plan](https://github.com/MatthiasBurger-Coder/Tiny-Swarm-World/blob/2d61fc2fe489c65f95a70b5241166f3dd2572e8b/modules/tsw_windows_wsl/README.md#resource-planning-570).
Resolve shortages and review global changes with other WSL2 users before
approval. Confirm changed limits after a coordinated WSL restart.

For a new dedicated guest follow the
[feature approval, reboot and Ubuntu import procedure](https://github.com/MatthiasBurger-Coder/Tiny-Swarm-World/blob/2d61fc2fe489c65f95a70b5241166f3dd2572e8b/modules/tsw_windows_wsl/README.md#dedicated-guest-569).
After an approved feature change, restart Windows manually if required,
repeat preflight and review the plan again. Continue only after a successful
`-Provision` report for `TSW-Ubuntu` and `tswoperator`. Keep session activation
separate. Existing manual installations cannot be adopted by this mode.

Open **Windows PowerShell** and an **interactive Bash terminal inside the
selected distribution**. Keep Bash open during verification. WSL may stop
an idle distribution. In PowerShell, set the exact registered name once
per session. Never rely on the default distribution.

```powershell
wsl.exe --list --verbose
$Distro = Read-Host 'Exact WSL2 distribution name'
node.exe --version
Get-NetTCPConnection -State Listen -LocalPort 80,443 -ErrorAction SilentlyContinue |
    Select-Object LocalAddress,LocalPort,OwningProcess
Get-PSDrive -PSProvider FileSystem
```

Run Windows scripts from a trusted local Windows checkout. Under
`RemoteSigned`, Windows can reject unsigned scripts reached through the WSL
network share. Keep the policy in place and use the same reviewed revision
in both checkouts. See the [wrapper modes and exit codes](https://github.com/MatthiasBurger-Coder/Tiny-Swarm-World/blob/2d61fc2fe489c65f95a70b5241166f3dd2572e8b/modules/tsw_windows_wsl/README.md#windows-wrapper).

Check WSL version 2 and space on the Windows volume backing the guest.
Record ownership of existing services and rules. Windows hosts entries
and loopback ports are shared across users. WSL distributions
can also share network and firewall state. Stop on another owner's 443,
overlapping Incus subnet, active competing Incus daemon or unexpected
bridge target. Obtain a handover before pausing an old deployment. Never
flush the firewall, reset the guest or remove another distribution.

### Stage the Linux workspace

After provisioning, use a clean, reviewed Windows checkout on a drive
visible to the selected WSL2 guest. The guest needs system Python 3,
Git, `wslpath` and `findmnt`. The following PowerShell command starts
the selected guest if necessary and writes to the operator's home.

```powershell
git rev-parse HEAD
./modules/tsw_windows_wsl/stage_workspace.ps1 -Distro TSW-Ubuntu -LinuxUser tswoperator -Repository /home/tswoperator/Tiny-Swarm-World
```

The [staging command](https://github.com/MatthiasBurger-Coder/Tiny-Swarm-World/blob/2d61fc2fe489c65f95a70b5241166f3dd2572e8b/modules/tsw_windows_wsl/stage_workspace.ps1)
uses the Windows wrapper's revision and Classic free-space minimum.
Choose an existing parent directory under the operator's physical home.
Windows Git exports committed HEAD and its history into a private temporary
bundle (maximum 1 GiB). For a new ext4 checkout the guest verifies the
private copy's SHA-256, Git bundle and exact revision before publishing a
detached checkout without a remote. The guest never opens Windows Git
metadata. Do not relax Git ownership checks. Existing checkouts must
already be clean at that commit and are never reset.
Stop on mismatches, redirections, unsafe ownership or failed 0600 probes.
Keep the ignored `.tiny-swarm-world` directory private. The binding step
below writes `.tiny-swarm-world/wsl-host-binding/host-bindings.json`.
Keep TLS under the same operator's Linux home. Repeat qualification if
the environment or mounts change. Leave package setup to Linux preparation.

Record both full Git revisions, UTC time, exit status and the qualification
message for [#572](https://github.com/MatthiasBurger-Coder/Tiny-Swarm-World/issues/572).
Repeat staging to check reuse. Omit credentials and file contents.
Run the following inventory from the staged checkout.

**Bash**, from the clean Git root on the Linux filesystem, with the
approved installation environment loaded. Keep secrets out of commands,
history, transcripts and Git. Do not copy a previous installation's state.

```bash
printf '%s\n' "$WSL_DISTRO_NAME"
git rev-parse --show-toplevel HEAD
git status --short
ps -p 1 -o comm=
uname -m
nproc
free -h
df -h .
ip -4 -brief address show dev eth0
ip -4 route
sudo -v
sudo ss -ltnp 'sport = :443 or sport = :54443'
```

Require the selected name, systemd, x86_64 and sufficient capacity
(at least eight CPU threads, 16 GiB RAM and 150 GiB free for preflight).
Review guest routing for Incus separately from Windows forwarding.
Record UTC time and revision. Keep protected state directories
at mode 0700. Resolve group/world-writable checkout paths before setup.

## 2. Prepare

Use the [Linux prerequisites](../../03-user-guide/user_guide/installation.adoc#wsl2-installation).
The following commands replace the manual archive extraction. The scripts
use Ubuntu 24.04 amd64 system Python 3.12, Git, OpenSSL, curl, iproute2
and Node.js with HTTP/2 support. Use approved packages and
the same reviewed revision on both sides. Certificate operations use
the separate root-owned access environment. System Python launches the
integrity check and runs the privileged unit installer.

**Once per dedicated guest, after approval.** Review the four PyPI wheel
pins in [access_runtime.py](https://github.com/MatthiasBurger-Coder/Tiny-Swarm-World/blob/2d61fc2fe489c65f95a70b5241166f3dd2572e8b/modules/tsw_windows_wsl/access_runtime.py).
Download as the owner into a new directory. Stage only those wheels in
a new protected directory. The offline installer rechecks the hashes and
uses the pip wheel only during provisioning. Keep project dependencies separate.

```bash
launcher=(/usr/bin/python3 -I -S -B modules/tsw_windows_wsl/access_runtime.py)
wheels=$(mktemp -d)
"${launcher[@]}" --download "$wheels/files"
sudo -v
stage=$(sudo mktemp -d /root/tsw-access.XXXXXXXX)
sudo install -m 0600 "$wheels/files/"*.whl "$stage/"
sudo "${launcher[@]}" --install-from "$stage"
```

Stop on any error. Repeating installation verifies the existing environment
without overwriting it. The WSL maintainer reviews all wheel releases and
hashes together, advances the versioned directory for upgrades, and retests
both launchers. After a system Python change, verify ownership and archive
the previous environment before reprovisioning. Roll back the checkout and
matching environment together. Keep access blocked if verification fails.

**Bash, repository root.** Check that the distribution name printed in
step 1 matches the Windows selection. Set these variables again after login.

```bash
access=(/usr/bin/python3 -I -S -B modules/tsw_windows_wsl/access_runtime.py --distro "${WSL_DISTRO_NAME:?}")
"${access[@]}" --prepare-binding
```

The [stdio binding](https://github.com/MatthiasBurger-Coder/Tiny-Swarm-World/blob/2d61fc2fe489c65f95a70b5241166f3dd2572e8b/modules/tsw_windows_wsl/README.md#wsl-06-bridge-decision)
identifies the selected distribution. Stage it only in the private guest checkout.
Install a reviewed Node runtime in the guest at `~/.local/bin/node` or
`/usr/bin/node`. Check that `node.exe` and `wslpath` are on the guest PATH.
The isolated test used Linux Node 22.22.1 and Windows Node 26.15.1.

Windows allows 60 seconds for cold WSL startup and verification of all 24
loopback listeners, their owner, registration and revision. A late proof
is rejected. A child process exit stops the wait immediately.

**Previous service installations.** From the original reviewed release,
remove only the verified TSW inventory task and use the owning bridge's
uninstall action. Verify release of all owned ports. Retire the matching
guest HTTPS unit and its rules before preparing a new binding. Preserve
unrelated rules and distributions. Never reset IP Helper globally.
Ensure each approved service hostname resolves only to 127.0.0.1 on Windows.
Review any necessary hosts entries separately before changing them.

```bash
"${access[@]}" --prepare-binding --apply
```

If using a reviewed `TSW_INFRA_ROOT` override for a distinct, non-overlapping
Incus bridge, restore the **same** path for all operations.

```bash
export TSW_HOST_BINDINGS_PATH="$PWD/.tiny-swarm-world/wsl-host-binding/host-bindings.json"
export TSW_LXC_PROXY_LISTEN_ADDRESS=127.0.0.1
sudo -v && ./modules/tsw_native_linux/boostrap/prepare_linux.sh --dry-run
```

Use the Windows wrapper's approved `-PrepareLinux` stage for the named
guest. It launches the owner-session bridge before Linux preparation.
The bridge binds 24 Windows loopback listeners and opens one HTTP/2
session to the guest. The process stops on a conflicting port.
The read-only preview can report pending prerequisites. Managed WSL preparation
requires the checkout's `.tiny-swarm-world/install-venv/bin/python` even if
system Python already has the dependencies. Approve the Linux environment
step to create the locked environment. The acceptance controller checks the
private configuration with that interpreter after preparation.
Use the checkout's editable environment and hashed lockfiles as described
in the installation guide. Check the actual client **and** server with
`incus version`. The tested guest used Ubuntu 26.04, Incus 6.0.5/6.0.5
and the approved local Ubuntu image. Check the
[capability matrix](https://github.com/MatthiasBurger-Coder/Tiny-Swarm-World/blob/2d61fc2fe489c65f95a70b5241166f3dd2572e8b/modules/tsw_core/infra/config/incus-profile-capabilities.json)
on this revision. The matching 7.8 pair has a separate
[Ubuntu 24.04 amd64 WSL2 listener qualification](../../07-evidence-release/evidence/incus-7.8-wsl-listener-qualification.md).
Check both versions and the guest release. This qualification covers the
profile listener only. It grants no permission to replace another guest's
bridge. Never downgrade a daemon or edit the matrix to force admission.

When the first local `dir` pool reaches `Created`, Incus can advertise its
active storage driver and version and reorder the supported driver list.
Preparation checks the version against the advertised local driver and
requires unchanged driver records and unrelated server settings. Planning and
verification compare each instance driver with its corresponding version.
Reordering complete pairs or supported storage records is harmless. If the
result is `PARTIAL`, inspect a fresh preview before approving further work.

**Bash, after preparation.** Require the same guest, revision and complete port registry.

```bash
source .tiny-swarm-world/install-venv/bin/activate
incus version
incus list
incus network list
sudo -v && ./install.sh --preflight
PYTHONPATH=. python -m modules.tsw_windows_wsl --check
```

Stop on any error. Verify HTTPS separately. A live transport cannot establish application health.

### Keep the prepared guest active

The guest Node process keeps WSL active during forwarding. For managed node startup at logon, use PowerShell in the Windows checkout under the distribution owner.

```powershell
$session = '.\modules\tsw_windows_wsl\windows_session.ps1'
& $session -Distro $Distro
```

For a temporary session, run `& $session -Distro $Distro -Foreground` in
a dedicated terminal. Close it with Ctrl+C after stopping the workload.
For recurring use, the following opt-in registers a task for the owner's
interactive logon and starts it immediately.

```powershell
& $session -Distro $Distro -Apply
& $session -Distro $Distro
```

The plain keepalive task runs WSL as the Linux user `nobody` with `/usr/bin/sleep infinity`.
It does not start Node.js. Choose the node startup policy below when the
bridge should start at logon.
It stores no password. It keeps the distribution and its workloads active
while the owner is signed in, consuming memory and CPU. It does not check
application readiness. Verify HTTPS separately after warmup. If a task
conflicts, inspect it in Task Scheduler before making changes.

**Experimental node startup (#574).** After a successful wrapper installation
or reconciled return, use PowerShell 7.3 or later. To opt in to starting the
original stopped nodes immediately and at owner logon, review the registered
task first. Remove a previous keepalive task separately before changing policy.
Keep both checkouts pinned and clean. Run setup and checks in the same
interactive Windows session. If a separate SSH session launched the bridge,
stop only that verified guest Node process before switching to the interactive
task. A second owner session cannot take over occupied listeners.

```powershell
& $session -Distro $Distro -Apply -StartNodes -ApproveRootObservations
& $session -Distro $Distro
```

This task checks the saved handoff digest, registration, bridge, Linux commit,
Incus ownership and node UUIDs. Review the two privileged reads before
opting in. The Windows distribution owner must have working WSL interop
at `/mnt/c/Windows/System32/wsl.exe`. The session uses that executable to
run the fixed listener inventory and the pinned process identity check
as root in the selected guest. The latter runs only for matching live
listeners. The Linux operator retains node control and journal access.
This option stores no password and installs no sudoers rule. Without
approval use the plain keepalive task.

The managed startup checks the Windows owner session, actual listeners
and a fresh guest challenge over the live bridge. No privileged inventory
task or cached heartbeat is used.

**Existing installation without a wrapper handoff (#574, experimental).**
Only a committed installation with controller and product revision
`1780746861b9e09ed3abf4717ee63229a1819a15` qualifies for this link.
Keep its original clean checkout, private state, binding and journal in place.
Use a separate clean ext4 checkout under the same operator, matching the
Windows helper revision, with its own editable install environment and
verified binding to the same bridge. Keep the guest open in a terminal.
Do not install the platform again or switch the original checkout.

Preview the link from PowerShell. Substitute the actual operator and paths.

```powershell
$helper = @{ Distro='TSW-Ubuntu'; LinuxUser='tswoperator'; Repository='/home/tswoperator/tsw-session' }
$original = Read-Host 'Original installation checkout in the guest'
$linker = './modules/tsw_windows_wsl/link_session.ps1'
$preview = & $linker @helper -InstallationRepository $original | ConvertFrom-Json
$preview
```

Check both paths, revisions and distribution. Approve only that digest.
This writes a separate owner-bound Windows record. It creates no
`install.json` and grants no resume, repair or upgrade permission.

```powershell
& $linker @helper -InstallationRepository $original -ApproveDigest $preview.Digest
& $session -Distro $helper.Distro
```

If inspection confirms a managed keepalive, remove it separately with
`& $session -Distro $helper.Distro -Remove` once safe. Stop on any conflict.
After reviewing the root observations above, opt in to immediate startup.

```powershell
& $session -Distro $helper.Distro -Apply -StartNodes -ApproveRootObservations -LinkDigest $preview.Digest
& $session -Distro $helper.Distro
```

Startup rechecks the original journal under its installation lock. If the
state changes, investigate before previewing again. To roll back, keep the
guest open, inspect and remove only the matching managed task, then use
plain `-Apply`. The saved link alone cannot start nodes.

**Optional recovery on the current installation.** Only use this after
approval for the six manager services `nexus_nexus`, `traefik_traefik`,
`swagger_swagger-ui`, `service-access_service-access-nginx`,
`swagger_swagger-nginx` and `jenkins_jenkins`. For this
profile pass the same committed checkout as both repository arguments to
`link_session.ps1` with `-IncludeServices`. Review the current revision and
digest, repeat with `-ApproveDigest`, then register the reviewed digest with
`-LinkDigest` and `-ApproveServiceRecovery` as below. The helper requires
stable missing overlay membership, an empty endpoint and no assigned IP.
It stops only the verified container once per owner logon and service.
Swarm must supply a new task and container with a verified attachment.
During startup each read-only snapshot allows up to 24 observations five
seconds apart for pending tasks and command failures, within the overall
420-second recovery budget. An ownership mismatch stops recovery immediately.
The session result records the failed phase. Claims and stop operations
are never retried.
Neither HTTP errors nor slow startup authorize a stop.

On cold start the current checkout waits up to 360 seconds for the enrolled
systemd node unit. It checks the committed installation and running topology
after the unit completes. The initial session before unit enrollment must
already have running nodes. This path never issues a second Incus start.
The owner task records `nodes-failed` or `services-failed` on a terminal
failure. Pending and historical results cannot establish recovery.

**Optional service recovery for the linked installation.** This requires
the protected Windows inventory above and the four existing single-replica
manager services Portainer, Service Access dashboard, Swagger Editor and
Swagger UI. With the manager running, add `-IncludeServices` to both link
commands. Review the new digest, which binds the manager, network, service
IDs and definitions. Add `-ApproveServiceRecovery` to the linked task
registration. Remove the previous managed task separately before switching.
Refresh the protected inventory immediately before activation.

After node verification, the guest checks the running tasks twice at
least ten seconds apart. Only a stable, empty endpoint and IP with no
matching member on `service_access_link` permits a stop. Swarm replaces
one container at a time. This can briefly interrupt the service.
Each attempt consumes a per-service Windows session allowance under
`~/.tsw-session-attempts` in the guest, even if interrupted. Leave these
records in place. A service definition change requires a new preview.

Check the separate `services-verified` timestamp. It requires the five
Windows HTTPS expectations below, Swagger HTTPS status, both internal
Swagger backends and all four attachments. A failed or pending check
leaves `services-unverified`. Investigate before intervening. To disable
automatic replacement, remove the recovery task and register the linked
node task without `-ApproveServiceRecovery`.

Run `& $session -Distro $Distro` again to see the timestamp and last
handoff result for the registered installation. Compare it with the
current task start time. An old result cannot qualify a new logon.
`preflight-unverified` means the session has not passed the checkout and
bridge checks. `nodes-unverified` means the node check is pending or
failed. The guest can stay active for inspection after a node error.
`nodes-verified` records the successful node check at that time.
Check application readiness and retained data separately.

For an approved Windows qualification, record the revision, task start time,
guest uptime, node UUIDs, replicas, authenticated service checks and retained
asset counts and hashes before logout. Repeat after owner logon and again
after a Windows reboot and logon. Check guest uptime again after an idle
interval. Record manual starts or repairs separately and mark automatic
startup unverified for that attempt. Compare with the [RC11 observations](../../07-evidence-release/results.md#windows-11-and-wsl2-rc11).

Before switching bridge targets or terminating this guest, stop the managed
nodes in the order in step 6, then run `& $session -Distro $Distro -Remove`.
This removes only the matching task. After restoring the original bridge
target, repeat `-Apply` if desired.

**New, approved deployment only.** Use a clean revision containing
[the experimental entry](https://github.com/MatthiasBurger-Coder/Tiny-Swarm-World/blob/2d61fc2fe489c65f95a70b5241166f3dd2572e8b/modules/tsw_windows_wsl/README.md#experimental-host-verification).
Confirm the selected service profile, prepared image, resource plan,
protected credentials and privileged ingress permission first. Set
`TSW_LXC_ALLOW_PRIVILEGED_SWARM_INGRESS=1` only if the reviewed plan
requires it and the operator explicitly approved it. Keep sudo
authentication in this terminal. This command can create nodes and services.

```bash
sudo -v && PYTHONPATH=. python -m modules.tsw_windows_wsl --live --approve-live
```

The module repeats the read-only check before opening setup or recovery.
It then selects the WSL2 adapter for this invocation only. The standard
Classic command still selects native Linux. A successful installer
preflight alone does not establish that the WSL2 adapter can run.

Record the exit code and the JSON events on standard error. The initial
`verify` has its own `check_id`. The actual `prepare` and `verify` events
share a second ID. Each records the environment, status and reason.

| Reason | Next step |
|---|---|
| `bridge_verified` | Host verification passed. Check service readiness separately. |
| `unsupported_host` | Check the selected WSL2 distribution and interop signals. |
| `bridge_unverified` | Check the binding, revision, owner session, Node interop and private `.tiny-swarm-world/stdio.sock`. Repeat `--check`. |
| `live_consent_missing` | Confirm authorization before using both live flags. |
| `dispatch_error` | Stop and inspect the host detector and local Python environment. |

Record the last completed phase. A failed deployment
stays failed even if individual websites work. For a retained operation
see [recovery](#7-recovery-and-rollback). If setup reached ingress, the
following checks can isolate a separate access problem.

## 3. Locate the failed hop

Windows browser → Windows 127.0.0.1:443 → HTTP/2 CONNECT over stdio →
guest 127.0.0.1:443 → Incus → Traefik. Check each hop independently.

**Bash.** Inspect the intended project and the [selected CA](../../03-user-guide/user_guide/manual-host-steps.md#locate-and-inspect-the-public-ca).
The examples use the managed issuer. For an external issuer use its
approved public bundle and revocation service instead of local signing.

```bash
tls=${TSW_LOCAL_TLS_STATE_ROOT:-${XDG_STATE_HOME:-$HOME/.local/state}/tiny-swarm-world/tls/traefik}
# The guest destination is always loopback.
incus list
sudo ss -ltnp 'sport = :443'
for service in portainer nexus infisical service-access traefik; do
  getent ahosts "$service.tsw.local"
done
incus exec swarm-manager -- docker node ls
incus exec swarm-manager -- docker service ls
openssl x509 -in "$tls/ca.crt" -noout -subject -dates -fingerprint -sha256
openssl x509 -in "$tls/tls.crt" -noout -issuer -dates -fingerprint -sha256
curl -q --noproxy '*' --cacert "$tls/ca-bundle.pem" --max-time 10 \
  --resolve portainer.tsw.local:443:127.0.0.1 -sS -o /dev/null -w '%{http_code}\n' \
  https://portainer.tsw.local/
```

Require three owned Ready/Active members, one leader, desired replicas,
one Incus-owned loopback 443 listener and HTTP 200 after startup. Repeat the check from Windows.

| Observation | Action |
|---|---|
| Guest loopback fails | Check the manager, Traefik, SNI and backend readiness. |
| Only Windows fails | Verify the owner session, listener PID and live challenge before TLS checks. |
| Windows curl 60 | Inspect the actual issuer, host name, time and trust store. |
| Windows curl 35 | Read the Schannel message. A reset and `0x80092012` need different repairs. |
| HTTP 502 or 404 during startup | Wait for application readiness, then inspect the affected service tasks and routes if still failing. |
| `deployment:infisical-sync` | Check the selected existing Traefik certificate, key and dashboard secret **names**. The experimental entry fills missing default references. Never print secret values. |

## 4. Guest forwarding

The stdio bridge connects directly to guest loopback. Provision the node
startup unit and certificate ledger separately. Retire any legacy relay
before applying this version.

An absent unit is expected on first use. The installer requires a clean
checkout at the original controller revision containing these scripts,
a completed manager profile checkpoint with no pending action, all three
running nodes, the same UUIDs and installation and operation markers.
Run with no competing setup or cleanup. Check that the default Incus
remote is local and the selected project is `default`. The guest entry
uses the `access` Bash array from step 2 and `tls` from step 3.
Check the owner and permissions of the checkout's state directories after
deployment. If the installer created `.tiny-swarm` at mode 0755, verify that
it is an ordinary directory owned by the operator inside this checkout.
Apply `chmod 700 .tiny-swarm` to that directory alone before provisioning.

```bash
ca_sha=$(openssl x509 -in "$tls/ca.crt" -noout -fingerprint -sha256 |
    cut -d= -f2 | tr -d ':' | tr '[:upper:]' '[:lower:]')
printf 'Approved CA SHA-256 to compare on Windows: %s\n' "$ca_sha"
"${access[@]}" --ca-sha256 "$ca_sha"
```

Compare this fingerprint to the intended issuer before applying.
**First issuance only.** Use the following command only when the CA
owner confirms exclusive custody for this dedicated test installation,
no earlier CRLs and no revocations. Missing records alone prove none of
these conditions. For unknown history, external issuers or a lost ledger,
stop and obtain the authoritative issuer records. Never recreate an
empty list to clear an error.

```bash
"${access[@]}" --ca-sha256 "$ca_sha" --apply --initialize-crl
```

**Subsequent runs with an existing ledger** use this command instead.

```bash
"${access[@]}" --ca-sha256 "$ca_sha" --apply
```

Record the printed CRL SHA-256 and next update. A successful repeat
reuses the signed list and the matching system files. A differing or
partial install stops for review. In particular, hand-built N26 units
are rejected. Check `systemctl is-enabled tsw566-n26-nodes.service`,
`systemctl is-active tsw566-n26-nodes.service` and the Incus listener on
loopback TCP 443.

## 5. Trust and revocation

**PowerShell 7.3+ on Windows, from a clean checkout of the guest revision.**
Use the Windows owner with Schannel curl, certutil and WSL interop.
Confirm the reviewed root in that owner's desktop session. A non-interactive
SSH session can fail with `0x80070032` when Windows needs a confirmation dialog.
Do not broaden trust to the machine to suppress that prompt.
The current verifier requires the verified #569 registration for
`TSW-Ubuntu` and `tswoperator`. Preserve any previous experiment separately.
Obtain the Linux user and root path from `id -un` and `pwd -P` in Bash.
Use a Linux checkout path without spaces. Use the exact lowercase
64-character certificate and CRL SHA-256 values confirmed in step 4
through a trusted channel. The CA digest is over DER, not the PEM file.
If necessary, read the current CRL number from `$tls/revocation/ledger.json`
and hash that numbered `.crl` file with `sha256sum`. Never transfer keys.

```powershell
$Access = @{
    Distro = $Distro
    LinuxUser = Read-Host 'Linux installation owner'
    Repository = Read-Host 'Absolute repository path inside WSL'
    CaSha256 = Read-Host 'Verified CA certificate SHA-256'
    CrlSha256 = Read-Host 'Verified binary CRL SHA-256'
}
$Script = './modules/tsw_windows_wsl/windows_access.ps1'
& $Script @Access
```

If the Linux deployment uses a nondefault TLS directory, add
`$Access.TlsRoot = Read-Host 'Absolute guest TLS directory'` before
running the script. The inspection invokes the guest's read-only public
export after the same ownership and revision checks used by `-Diagnose`.
Require only IPv4 loopback answers for the five service names on both
sides, one Windows 443 mapping to the guest and isolation of port 54443.
Resolve any guest DNS drift before trust installation. A missing root or list stops
the first inspection. Resolve any other error before applying.

With approval to trust this dedicated issuer for the current Windows user,
run the following. Record the store, root thumbprint and CRL store ID,
including which entries were already present. Preserve pre-existing entries.

```powershell
& $Script @Access -Apply
```

Use `-Apply -TrustMachineRoot` **only** with separate machine-wide approval
in an elevated session as the same owner. This trusts all certificates
issued by this CA for all users. A matching root is reused. The CRL
is installed only in `CurrentUser\CA`. Repeat the user check for any
additional account. See [browser-specific trust](../../03-user-guide/user_guide/manual-host-steps.md#windows-and-browser-trust).

The new fixture's first CRL lasts until this CA expires. This is a
test-only choice. The leaf has its own expiry. There is no automatic
revocation feed. On any revocation, issue and distribute an updated list
immediately, preserving all revoked serials and incrementing the CRL
number. Retire the earlier list by exact ID. A changed or expired list,
root or leaf requires issuer review. Never disable verification. Windows
can consult a [local CRL](https://learn.microsoft.com/en-us/windows/win32/seccrypto/certificate-revocation-list-semantics)
even without a distribution point in the certificate.

## 6. Acceptance

**Windows PowerShell.** Run `& $Script @Access` without `-Apply`.
It verifies the online chain, actual leaf and root, then checks the
routes below. Require exit code zero in a script invocation or the final
`Windows HTTPS verified` line interactively. The following equivalent
route checks are for manual diagnosis when the script fails.

```powershell
# The wrapper checks transport ownership before TLS verification.
$expected = @{portainer=200; nexus=200; infisical=200; 'service-access'=200; traefik=401}
$deadline = (Get-Date).AddMinutes(5)
do {
    $failed = @()
    foreach ($service in $expected.Keys) {
        $name = "$service.tsw.local"
        $ips = @([Net.Dns]::GetHostAddresses($name) | ForEach-Object { $_.IPAddressToString })
        if ($ips.Count -ne 1 -or $ips[0] -ne '127.0.0.1') { throw "Unexpected DNS for $name" }
        $code = curl.exe -q --noproxy '*' --connect-timeout 4 --max-time 10 -sS -o NUL -w '%{http_code}' "https://$name/"
        $rc = $LASTEXITCODE
        Write-Output "$name curl=$rc HTTP=$code"
        if ($rc -ne 0) { throw "Inspect transport or TLS for $name" }
        if ([int]$code -ne $expected[$service]) { $failed += $name }
    }
    if ($failed.Count -gt 0) { Start-Sleep -Seconds 10 }
} while ($failed.Count -gt 0 -and (Get-Date) -lt $deadline)
if ($failed.Count -gt 0) { throw "Routes not ready: $failed" }
```

The five-minute window is a diagnostic bound. Do not convert a timeout
into a pass. These expectations apply to the observed service selection.
Also verify every other selected route, [sign in](../../03-user-guide/user_guide/usage.adoc#open-the-services)
and record an approved non-sensitive persistence marker. HTTP 401 on
Traefik proves a challenge only. Do not record credentials, response
bodies, cookies or authorization headers.

**Isolated restart.** Schedule downtime. Confirm no setup, recovery or
other workloads are running. Check the three identities against the
installation checkpoint again. Stop on any mismatch or failed stop.

```bash
incus stop swarm-worker-2 --timeout 90 &&
incus stop swarm-worker-1 --timeout 90 &&
incus stop swarm-manager --timeout 90
```

Only after all stops succeed, close the guest terminal. In the same
Windows session confirm the exact name again, terminate only that guest,
then start it and keep its terminal open.

```powershell
wsl.exe --list --verbose
if (-not $Distro -or (Read-Host 'Confirm exact distribution to restart') -cne $Distro) { throw 'Target mismatch' }
wsl.exe --terminate $Distro
if ($LASTEXITCODE -ne 0) { throw 'Termination failed' }
wsl.exe -d $Distro
```

After the managed session restarts, repeat steps 3 and 4 without manual
node starts. Repeat `& $Script @Access` without `-Apply`, the probes,
logins and marker check. Verify the 24 listeners and fresh ping again.
Recheck the node UUIDs, replica counts and absence of unexpected listeners.
Record UTC times, Git revision, versions, intervention list and sanitized
before/after results. A distribution restart does not prove a Windows
reboot or unattended operation after idle shutdown.

## 7. Recovery and rollback

- **Interrupted setup.** Retain the checkout, original revision, intent,
  service selection, protected environment and journal. Resolve the cause.
  For a failure at deployment apply after a long image preparation,
  inspect the failed phase and the operation checkpoint. Verify the manager
  and worker identities. Check the original terminal's sudo status with
  `sudo -n -v`. A lifecycle error alone does not establish a sudo timeout.
  Stop on a pending action, changed identity or uncertain ownership.
  For an approved retry of an uncommitted operation, restore all step 2
  exports, including the same infrastructure override and credential source,
  and run the following in the same authenticated terminal.

  ```bash
  sudo -v && PYTHONPATH=. python -m modules.tsw_windows_wsl --live --approve-live --recover
  ```

  Require successful deployment and platform verification, exit code 0
  and a committed installation with no pending action. Keep the two
  attempts separate in the evidence.
  Never transplant an intent or edit a digest. A legacy checkpoint with a
  changed full digest and no recovery digest remains blocked. Preserve
  it for investigation. The newer comparison was tested in memory only.
- **Bridge failure.** Check both Node runtimes, the registered session and the port owner. Keep foreign listeners intact.
- **Withdraw this fixture.** Verify the node unit and pins before stopping `tsw566-n26-nodes.service`. The oneshot has no node shutdown action. Preserve Incus data.
- **Retire trust.** In PowerShell, set `$CrlId` to the recorded store ID.
  Inspect `certutil.exe -user -store CA $CrlId`. Verify issuer, number
  and hash. Only for the confirmed obsolete installation-owned list,
  run `certutil.exe -user -delstore CA $CrlId`. Recheck the store.
  Remove only an installation-owned root by recorded store and thumbprint
  after checking all dependent installations. Never delete the CA key,
  ledger, journal or previous deployment as a troubleshooting shortcut.
  Hand Windows bridge changes back to its owner. Verify unrelated Windows
  rules and the original distribution are unchanged.

### Retire a disposable installation

1. Compare the original registration, owner, installation receipt, guest path and task action with current inventory. Stop on drift. Confirm that permanent deletion of the guest and its data is authorized. Keep unrelated distributions and the default selection intact.
2. Stop the nodes in section 6 order. Remove the matching task with `& $session -Distro $Distro -Remove`, close the verified bridge and retire installation-only trust as above. Remove only recorded TSW hosts entries that still match. Check that the owned listeners have closed.
3. Only for the verified disposable registration, run `wsl.exe --unregister TSW-Ubuntu` in owner PowerShell. This destroys its filesystem. Compare `wsl.exe --list --verbose` and unrelated user data with the original inventory. Inspect residual test tasks and receipts individually before removing them.
4. If global limits changed, compare the current Windows profile's `.wslconfig` with the approved post-change copy. If unchanged, restore the original from the planner's private `Backup` or remove the unchanged TSW-created file if originally absent. On intervening edits coordinate a selective rollback with the other owners. Leave shared Windows features enabled unless separately approved. Coordinate any WSL-wide restart and verify the original limits and unrelated workloads afterwards.

## On-demand updates from Windows

Use PowerShell 7.3 or later as the registered Windows owner. From the
clean management checkout, run the launcher against the **already running**
WSL2 installation.

```powershell
.\tsw.ps1 update --check --json
.\tsw.ps1 update swagger --preview
.\tsw.ps1 update --all --preview
```

The launcher checks the owner record, installation receipt, distribution
registration and Linux account. It never selects the default distribution
implicitly. A missing receipt, a stopped guest or a changed registration
blocks dispatch. Leave the original installation checkout in place.
When the Windows management revision differs from the installation,
prepare a matching clean guest checkout and its installation environment
at `/home/<linux-user>/tsw-management-<full-management-revision>`.
Keep the enrolled guest binding intact.

For a reviewed product pair, use `.\tsw.ps1 update --preview` and select
`--to <reviewed-tag>` if needed. Product previews, product execution and
live application changes require separate permission to inspect relay
ownership and read root-owned node unit hashes. Approve the interactive
prompt or supply `--approve-relay-inspection` only for these requests.
Keep the verified bridge and session active throughout the operation.

Review the [selection and recovery rules](../../03-user-guide/commands.md#on-demand-updates).
Replace `--preview` with `--live` for an approved change. Unattended
execution also requires `--approve-live`. Relay inspection alone grants
no update authority. After interruption, preserve the original target,
checkout and registration. Request `--recover --preview` before any
live recovery. If session verification fails after dispatch, inspect the
guest journal before retrying.

## Product upgrade on WSL2

### Identify the Beta-1 development revision

The following snapshots share package version `0.6.3` and the same
dependency lock. On 2026-12-23 the Beta-1 draft pointed to `786b30f1`.
The WSL controller at `17807468` already contains that commit. Moving
back to the draft basis would discard later changes.

| Commit in ancestry order | Role |
|---|---|
| `a0b89db716e96b088a1d7405df738a92c02384aa` | Tag `0.6.3` (RC-6.3) |
| `786b30f135a0504ba5ab13ef55bc3096c2506709` | Beta-1 draft basis |
| `1780746861b9e09ed3abf4717ee63229a1819a15` | WSL controller after #571 |
| `46071658a0773693b9205290183a2d02e144d55a` | Windows session helper for #574 |
| `9d1de0ae3213804aefcc7bb6321134643ddf5c6f` | #574 merge |

Use `git rev-parse --verify HEAD` in each checkout. Diagnostics identify
these snapshots by role and short commit only after an exact full match.
None of these five commits forms an admitted pair for
[WSL2 product upgrades](../../03-user-guide/user_guide/product-upgrades.md).
The 0.6.3 target is available for the separate native Linux transition.
The #571 to #574 changes include Windows session registration and
checkpoints, guest recovery and Linux relay verification. The helper
revision cannot substitute for the installed product revision. Preserve
the task's script path and pinned checkout until a reviewed migration exists.

### WSL successor preview

The Windows preview list is empty. No Beta-1 successor can currently
be requested. To qualify a future release, review the
[Linux successor policy](../../03-user-guide/user_guide/product-upgrades.md#wsl2-successor-review-on-the-beta-1-line)
first. The matching management checkout reads `windows` from
`modules/tsw_core/src/product-successors.json`. Only `preview` and
`execute` include the revision in the Windows preview list.
Use a matching prepared guest controller and retain the enrolled #574
recovery helper. For the initial successor preview, Windows can verify the
running recovery task from a separate management checkout. It checks the
registered action, reviewed helper files and link checkpoint without
executing the old helper. The guest checks the management revision and
compares the link's creation journal hash before and after the preview.
Stop if task ownership, the journal check or relay inspection fails.

For a reviewed successor preview, pass `-Update`, `-Distro`, `-LinuxUser`,
`-Repository` (management checkout) and `-InstallationRepository` (source).
Set `-SourceRevision` to the full `17807468` revision from the table
and `-TargetRevision` to the reviewed target commit. Include
`-ApproveRelayInspection` and supply the protected `-InfrastructureRoot`
when applicable. Omit adoption, recovery and apply options. Windows
checks the exact pair before host inspection. The guest independently
maps the target commit to one reviewed Linux release, verifies the
original schema 2 installation and requests only `--preview --json`.
The guest rejects missing or ambiguous release mappings. No task,
checkout or installation is switched by this preview.

### Execution and recovery controls

No Windows execution grant is published. A future transition requires
a single matching entry with both `windows` and `wsl2` set to `execute`.
Linux checks its own grant again. Keep the management checkout,
running recovery task, linked installation and relay unchanged. A product
switch grants no permission to start a new session.

After separate release and operator approval, add `-ApplyUpdate` to the
reviewed request and confirm the Linux prompt. For an interrupted operation
use the same source and target with `-ApplyUpdate -RecoverUpdate`. Omit
adoption and infrastructure arguments on recovery. Stop on any ownership
change. Inspect the journal before retrying because the guest may already
have committed. Repeat the original apply request to verify `no_op`.

### WSL-10 live acceptance and handoff

For [#575](https://github.com/MatthiasBurger-Coder/Tiny-Swarm-World/issues/575)
and [#579](https://github.com/MatthiasBurger-Coder/Tiny-Swarm-World/issues/579),
record the management commit, exact source and target commits, preparation
path and reviewed release decision. The [RC11 campaign](../../07-evidence-release/results.md#windows-11-and-wsl2-rc11)
used an isolated acceptance controller. Its approval does not populate the
ordinary wrapper's empty pin lists. Do not edit them to force an upgrade.
For isolated recovery observations, authenticate to Portainer afresh each
time and compare the same marker. Keep tokens out of evidence.

Before a #579 campaign, provision the
[trusted controller key and independent audit pin](../../../../modules/tsw_windows_wsl/ACCEPTANCE.md#runner-trust-and-evidence).
Keep each signed JSON report with its content-addressed observations.
Unsigned earlier runs cannot qualify a new campaign.

For an older product candidate, follow the
[isolated upgrade diagnostics procedure](../../../../modules/tsw_windows_wsl/ACCEPTANCE.md#isolated-upgrade-diagnostics)
to run observations from the pinned management checkout. Keep diagnostics
separate from signed acceptance evidence.

For each #579 source installation, follow the
[source preparation and inspection contract](../../../../modules/tsw_windows_wsl/ACCEPTANCE.md#lab-contract).
Use the original guest CLI at `17807468`. After explicit linked recovery
activation, inspect the separately approved draft with `-InspectSource`.
Review the six private digests before approving the final plan. A draft
cannot authorize a release, a new registration or an upgrade.

For #579 AC-08, the observed 18/19 split includes 18 long-running services
with 20 replicas and one completed `pulsar_pulsar-manager-bootstrap`.
Keep all 19 names in the plan. Count only the 20 running replicas in this
fixture. Verify the latest bootstrap task separately at 0/1, state
`complete`, exit code 0. A running retry or a failed latest task blocks
the upgrade. See the [cluster regression](../../../../modules/tsw_windows_wsl/tests/test_acceptance.py).

For the original schema 2 installation with no external overrides, use
`markers: manifest-v2` in the upgrade specification. The probe checks the
expected product revision separately and compares the selected services
and remaining manifest fields across apply and repeat. Keep separate file
checks for installations that use private override and selection files.

Check that unknown and unapproved targets exit with code 3 before host
inspection. Once an executable transition is approved, compare a normal
upgrade and an interrupted upgrade on separate equivalent installations.
Resume from the Linux journal and require a verified `no_op` on repeat.
Compare data markers, private overrides, service selection, authenticated
Windows logins, relay ownership and the single owner task before and after
each scenario. Record skipped checks and manual interventions separately.

### Historical prepared-Git transition

The [historical release pair](../../03-user-guide/user_guide/product-upgrades.md#historical-rc-5-transition)
is outside the WSL-10 live test matrix. Both releases report package version
`0.2.0`. Use the full commits below. A recent experimental installation,
a session link, and native-only RC-6 releases are ineligible.

Exit 3 identifies the requested pair before Windows inspects the guest.
Supply the exact lowercase commits without whitespace or invisible characters.
If the guest checkout differs, the guest reports the observed Git HEAD
using a known release or package label. Unknown revisions stay masked.
Neither refusal establishes the installed manifest version. Preserve the
original checkout and journal. Changing the requested commit cannot make
an installed 0.6.3 controller eligible for a downgrade.

Keep the clean 0.4.0 installation on ext4 as the state anchor. Prepare
a separate clean management checkout with the same commit as the Windows
wrapper, its Python 3.12 installation environment and the reviewed binding.
Use the running dedicated NAT guest. Require a healthy installed selection,
release metadata access, a verified backup and at least 2 GiB free for staging.
Stop concurrent writers. Keep both checkouts available through recovery.

Windows compares the distribution registration and optional owner task
before bridge verification, immediately before guest dispatch and on return.
It checks for duplicate task names across visible folders and compares
the task definition and state. An absent task must stay absent.
It leaves registration and trust intact. The compatibility flag
`-ApproveRelayInspection` permits checking the installed node unit and
script hashes. The guest compares the node invocation, stdio registration
and Windows process identity across the update. A changed identity blocks
application. Linux owns release admission and activation.
If ownership cannot be confirmed after a successful command, the wrapper
returns 1. A failed or interrupted command retains its nonzero exit code.
Linux may already have committed. Inspect the journal and ownership before
retrying. The checks compare observations within one invocation. A forced
process termination can prevent the final observation.

From the clean Windows checkout, adapt the paths and preview in PowerShell.

```powershell
$upgrade = @{
    Update = $true
    Distro = 'TSW-Ubuntu'
    LinuxUser = 'tswoperator'
    Repository = '/home/tswoperator/management'
    InstallationRepository = '/home/tswoperator/installed'
    SourceRevision = '346f4a43dbdc43380e7bc703ab185bc06746965b'
    TargetRevision = 'b3de7fa16e24c5702d61f855851c6c3255871489'
    ApproveRelayInspection = $true
}
./setup_wsl.ps1 @upgrade
```

For a missing source manifest, add `-AdoptionManifest` with the absolute path
to a verified credential-free inventory under the operator home for the
initial preview and application. For private overrides, also pass
`-InfrastructureRoot` with the original owner-only ext4 copy under the
operator home on both initial calls. The [provider-memory-v1 policy](../../03-user-guide/user_guide/product-upgrades.md#bound-effective-infrastructure)
admits only typed node memory overrides and reserves another 128 MiB.
Omit this argument for recovery and repeat so Linux uses its private binding.
Review the current manifest, pinned pair,
selection and migration impact. With live authorization, add `-ApplyUpdate`.
This previews again before Linux asks for confirmation.

The Linux journal at `.tiny-swarm-world/installation/product-upgrade.json`
owns recovery. Preserve the staged environment, active pointer and original
inventory. Stop on ownership drift. Recovery completes the pinned target.
Automatic downgrade, reverse migration and data restore are unsupported.

### Disposable Beta-1 revision test for #575

The test exercises the Linux upgrade service on fresh WSL2 copies of
`17807468` and activates `9d1de0ae`. Both snapshots report `0.6.3`.
The released controller rejects this pair and requires native Linux for
RC-6. This test grants no release approval. Keep the installed checkout,
operator configuration and credentials outside the test directory.

Use a private WSL2 Linux directory with a fresh empty home, a clean
management checkout at the full #574 merge commit above, and a trusted
local bare repository containing both commits. Verify the Git objects,
the separate test script and the offline Python 3.12 dependencies against
their trusted sources before execution. Use a copy of the locked packages
without startup hooks or links. Python 3.12 needs offline venv and pip
support. From the clean management checkout run

```sh
env -i HOME="$scratch/home" PATH=/usr/bin:/bin WSL_DISTRO_NAME="$WSL_DISTRO_NAME" \
  /usr/bin/python3.12 -I -S -B "$scratch/qualify_beta_upgrade.py" \
  "$scratch/snapshots.git" "$scratch/site-packages"
```

Copy the script from `modules/tsw_windows_wsl/tests/qualify_beta_upgrade.py`.
The fixture supplies the pinned plan, local checkout, WSL2 resource
checks and synthetic service identities. It uses a schema 2 catalog
inventory without an installation profile, a test data marker and a
private provider memory override. Each scenario requires a fresh preview,
activation, matching launcher inventory and a verified `no_op` on repeat.
The `staging` and `switched` cases inject an exception after journal
persistence and require explicit recovery with a new service instance.
These checks do not qualify the Windows update command, production
admission, power loss, actual workloads, persistent volumes or logins.

### WSL-12 automated regression checks (#577)

Run from the reviewed checkout. List the 15 packaged scenarios without
starting a guest. Use a disposable Linux virtual environment with the locked
runtime and access wheels installed as in the WSL Linux adapter job.

```sh
python3 -B -m modules.tsw_windows_wsl.scenario_suite --list
python3 -m modules.tsw_windows_wsl.tests.contracts
python3 modules/tsw_core/tools/linux/quality_gate.py quality
```

The Windows PR job parses and analyzes the scripts and runs Setup, Bridge
and ScenarioSuite with Pester. The Linux adapter job checks access, dispatch,
session startup, recovery, upgrade, diagnostics and the scenario controller
with fixtures. Missing, empty, skipped or failed required suites fail the
technical gate. Retain both JSON reports with the checked revision.
Report native Linux regressions and skip reasons separately.

Use the [packaged scenario guide](https://github.com/MatthiasBurger-Coder/Tiny-Swarm-World/blob/2d61fc2fe489c65f95a70b5241166f3dd2572e8b/modules/tsw_windows_wsl/ACCEPTANCE.md)
for prerequisites, expected outcomes and cleanup. [#579](https://github.com/MatthiasBurger-Coder/Tiny-Swarm-World/issues/579)
owns privileged execution and acceptance. PR jobs never run the host plan.
