# Tiny-Swarm-World-WSL

Experimental operator tools for a dedicated Ubuntu WSL2 NAT distribution.

## Status

Start with the [installation and restart checklist](../../documentation/handbook/04-operations/manuals/wsl2-service-access.md).
The [Windows wrapper](../../setup_wsl.ps1) supports preview, host diagnosis
and approved resource settings, feature changes and dedicated Ubuntu import.
Linux preparation and experimental deployment use separate interactive stages.
The original Tiny-Swarm-World-WSL commit
`c794e7fa335da0a54622efb270b4762bd0aa9039` contained only a README.
For the current manual prerequisites and limits, see the
[WSL2 installation guide](../../documentation/handbook/03-user-guide/user_guide/installation.adoc#wsl2-installation).

## Windows wrapper

Use PowerShell 7.3 or later from the monorepo root. Select one mode.
Run `./setup_wsl.ps1 -Preflight` before provisioning. No guest is required.
For preview or diagnosis, supply an explicit distribution, a non-root
Linux account and the absolute guest checkout path under `/home`.

```powershell
$target = @{
    Distro = 'TSW-Ubuntu'
    LinuxUser = 'operator'
    Repository = '/home/operator/Tiny-Swarm-World'
}
./setup_wsl.ps1 @target -DryRun
./setup_wsl.ps1 @target -Diagnose
```

| Mode | Contract |
|---|---|
| `-Preflight` | Read Windows readiness and print JSON. Exit 1 for blockers, 0 for pass or warnings. |
| `-PlanResources` | Preview the full Classic allocation. Add `-ApproveGlobalConfig` only after reviewing the global impact. |
| `-EnableFeatures` | With `-ApproveFeatures`, request one missing prerequisite and return to preflight. |
| `-Provision` | With `-ApproveProvision`, import or verify the dedicated guest using the current feasible allocation. |
| `-DryRun` | Validate input and print the check sequence without inspecting the host or invoking Git or WSL. |
| `-PreviewLinux` | Preview Linux prerequisites in the running, staged guest with the reviewed binding. |
| `-PrepareLinux` | Run Linux preparation with its own approvals. Review the preview first. |
| `-Install` | Require diagnosis, Linux preflight, installer preview and explicit confirmation before WSL setup. |
| `-Diagnose` | Inspect Windows, WSL, bridge, Linux recovery and eligible HTTPS routes. Add `-SanitizedReport` for [JSON and troubleshooting](../../documentation/handbook/04-operations/manuals/wsl2-service-access.md#read-only-diagnosis). |
| `-Resume` | Validate the original handoff and read the Linux creation journal and manifest. A committed installation returns without replay. |
| `-Update` | [Identify Beta-1 snapshots](../../documentation/handbook/04-operations/manuals/wsl2-service-access.md#identify-the-beta-1-development-revision) on refusal. Only the [historical 0.4.0 to 0.5.0 pair](../../documentation/handbook/04-operations/manuals/wsl2-service-access.md#historical-prepared-git-transition) supports preview. Other pairs exit 3. |
| `-Repair` | Show the original pending setup or completion action. Type `recover` to approve the displayed action. |

Linux stages forward the guest exit code, including 130 for declined deployment.
For wrapper checks, exit 0 means the selected check succeeded. Exit 1 means
a check failed. Exit 2 means missing, conflicting or invalid planner inputs.
Exit 3 means the requested lifecycle operation is unavailable. PowerShell
rejects unknown parameters before the planner runs.

Use trusted, clean Windows and Linux checkouts of the same reviewed commit.
Run the PowerShell scripts from the Windows-local checkout. Windows can
classify the WSL network share as remote and block unsigned scripts under
`RemoteSigned`. Keep the execution policy in place.
[Stage and qualify the guest checkout](../../documentation/handbook/04-operations/manuals/wsl2-service-access.md#stage-the-linux-workspace)
before binding or package setup. Prepare the guest on ext4 with the editable installation in
`.tiny-swarm-world/install-venv` and the [reviewed binding](../../documentation/handbook/04-operations/manuals/wsl2-service-access.md)
in `.tiny-swarm-world/wsl-host-binding`. Keep the selected guest active
throughout diagnosis. A guest that stops after the running check could
restart when Windows invokes `wsl.exe`. The wrapper never selects a default
distribution. It verifies the Windows Git root before reading the revision.
One guest invocation checks identity, checkout and Python package paths,
then runs `--check` only if all three checks succeed. The wrapper requires
exit 0, empty stdout and one successful WSL2 bridge event on stderr
matching the current request ID. Diagnosis carries this event inside
the guest snapshot and validates it before probing HTTPS.
After 120 seconds it stops waiting and closes the local client without
terminating the distribution. Check for an outstanding guest process before
retrying. This does not qualify a
deployment, login, Windows trust or reboot.

The root script wires [planning and orchestration](setup_plan.ps1) to
[Windows, Git, WSL and guest adapters](setup_adapters.ps1). Session inspection
uses the existing helper without task changes. Keep access and trust actions
in the separate tools below. Linux owns setup, service orchestration and
journal recovery. See the [staged installation draft](../../documentation/handbook/04-operations/manuals/wsl2-service-access.md#staged-installation-draft).
The wrapper serializes provisioning and stage handoffs with an exclusive
per-user file handle under `$env:LOCALAPPDATA/TinySwarmWorld/WSL`. Each
distribution has separate version 1 preparation and installation records.
`started` and `returned` track handoffs only. Preserve mismatched records.
See [session startup](../../documentation/handbook/04-operations/manuals/wsl2-service-access.md#keep-the-prepared-guest-active)
for the optional node policy and its qualification limits. Node startup
requires `-Apply -StartNodes -ApproveRootObservations`. Only the fixed
listener inventory and pinned process proof use the WSL owner's root
access. The per-distribution `.session-result` file records the last
handoff time and outcome for diagnosis only.

For the reviewed legacy installation without a wrapper handoff, follow the
[session link procedure](../../documentation/handbook/04-operations/manuals/wsl2-service-access.md#keep-the-prepared-guest-active).
`link_session.ps1` binds a separate helper checkout to the original journal
after digest approval. Task registration requires the same `-LinkDigest`.
The link leaves installation recovery and update eligibility unchanged.

Native Linux does not load
PowerShell. The [Windows wrapper check](#windows-wrapper-check-for-567)
covers diagnosis on a prepared guest.

### Windows host preflight (#568)

`Facts` contains Windows inventory for #570. `Checks` lists each result,
suggested remediation and whether setup could enable a prerequisite with
explicit consent. Commands are advisory. Preflight never starts a distro,
installs WSL, changes features, reserves resources or writes a report.
It queries `wsl.exe --version` only when the modern WSL service exists.
A legacy-only service or failed version probe blocks readiness.

The Windows 11 x64 check uses the workstation build, firmware virtualization
or an active hypervisor, Virtual Machine Platform and pending restart markers
from component servicing, Windows Update and pending file renames.
Elevation, the legacy WSL component and occupied ingress ports are advisory.
Check listener ownership before acting. An existing bridge may own the ports.

The [Classic projection](classic.json) uses the WSL2 `service-access` floor
and public TCP ingress from the shared registry. The adapter verifies its
SHA-256 and source hashes. After a source change, review the projection,
refresh affected hashes and the adapter digest, then run the projection test.
CPU threads, physical RAM and free bytes on the Windows profile drive are
initial bounds only. Use `-Diagnose` for the existing #588 guest and bridge checks.

### Resource planning (#570)

Run `./setup_wsl.ps1 -PlanResources` before creating a distribution. Inspect
`Preflight`, `Services`, `HostHeadroom`, `GuestCapacity`, `Shortages` and
`Changes`. Exit 1 blocks application for any readiness blocker, shortage
or ambiguous configuration. All services in the Classic `service-access`
manifest stay selected. Resolve insufficient overrides manually and repeat.

The Windows planning policy leaves two logical CPUs, 4 GiB RAM and 10 GiB
free disk for the host. Missing CPU and memory settings target the Classic
recommendation within those bounds, with memory rounded down to whole GiB.
`PlannedAllocation` includes an estimated 1 GiB for kernel memory and
10 GiB for Ubuntu and filesystem overhead. `GuestCapacity` subtracts
these allowances before comparison with Classic. Budget for the full
swap limit on the profile drive, defaulting to 25% of RAM rounded up
to whole GiB. With default swap the minimum example is 10 threads,
21 GiB RAM and 176 GiB free, including 6 GiB swap.

The new VHD can grow up to the smaller of its configured limit and
remaining backing space. A distribution location on another drive
blocks planning because preflight measures only the profile drive.
These estimates cannot guarantee runtime capacity. Recheck free disk
and usable memory inside Ubuntu after installation.

`ConfiguredLimits` uses existing settings or [WSL defaults](https://learn.microsoft.com/en-us/windows/wsl/wsl-config)
of all logical processors, half physical RAM and a 1 TiB VHD. These are
startup limits shared across WSL2 workloads, with a separate VHD per distro.
The report uses bytes. The UTF-8 reader accepts positive sizes in bytes or
binary MB, GB and TB and rejects duplicate resource keys or sections.

Only after reviewing the proposed settings for **all WSL2 distributions**
run `./setup_wsl.ps1 -PlanResources -ApproveGlobalConfig`. This recalculates
the plan and adds missing settings in the Windows profile's `.wslconfig`.
Existing files get a sibling backup named in `Backup`. Keep it private.
Repeat application leaves matching settings untouched. Failed verification
restores the original or removes a newly created file if still unchanged.
Inspect the file and backup on failure. Setup never stops workloads.
Coordinate a WSL restart separately before relying on changed limits.

### Dedicated guest (#569)

Use the same Windows account throughout. If preflight identifies a missing
enableable prerequisite, review its remediation and open an elevated console
for that account. Run `./setup_wsl.ps1 -EnableFeatures -ApproveFeatures`.
This requests VirtualMachinePlatform or WSL without a distribution. Exit 1
after a request means setup stopped for review. Save work and approve any
required Windows restart manually. Repeat `-Preflight` after restart and
approve the next missing prerequisite separately. The optional WSL1 feature
can remain disabled. Return to an ordinary interactive console.

Obtain a Canonical Ubuntu 24.04 amd64 WSL root filesystem tar archive with
systemd enabled and sudo installed. Verify the publisher's signed checksum
list independently. Use the approved SHA-256 from that list, never a hash
derived solely from the downloaded file. Keep the archive on trusted local
storage. Review `-PlanResources` again with the archive present. Resolve any
pending configuration changes and restart WSL separately as needed.

```powershell
$image = Read-Host 'Local Ubuntu WSL rootfs tar path'
$digest = Read-Host 'Publisher-verified SHA-256'
./setup_wsl.ps1 -Provision -ApproveProvision -UbuntuImage $image -UbuntuSha256 $digest
```

Approval covers the current allocation, import as WSL2 and creation of
`tswoperator`. Enter the new password and authenticate sudo at the guest
prompts. Never supply passwords as script arguments. Setup targets
`TSW-Ubuntu` explicitly. It never switches the existing default, unregisters
a distribution or activates the #588 session. Use
`wsl.exe -d TSW-Ubuntu -u tswoperator` for subsequent interactive work.

The WSL module stores `guest.json` under `$env:LOCALAPPDATA/TinySwarmWorld/WSL`.
Only a successful current run with `Status=verified` supplies the #571/#572
handoff. It includes the registration ID, source digest, guest and operator
names, versions, logical CPUs, usable RAM and free guest disk bytes. Recheck
backing space separately. A previous report is historical.

Repeat with the same digest and clean Git revision after interruption. Preserve unversioned guest records for manual review. A matching registration and
`registered` checkpoint allow retry of guest preparation without the archive.
If the checkpoint is missing after import, the name or storage is already
occupied, or the ID changed, stop and inspect the registration and files
manually. Never delete or adopt an unknown guest. Resolve systemd, sudo or
resource failures before proceeding. This step does not prepare a checkout,
run the installer or qualify Windows deployment.

### Merged dispatch check for #567

On 2026-12-21 the dedicated N26 test distribution passed the
[experimental host check](#experimental-host-verification) at merged revision
[`dd9293e5`](https://github.com/MatthiasBurger-Coder/Tiny-Swarm-World/commit/dd9293e5a62b59780a3dc9806a0e0ff6015de933).
The existing guest entry ran as a non-root user on ext4.
The check used a temporary archive from the guest's Git repository, the
existing Python dependencies and the reviewed N26 binding. Temporary import
paths resolved both core packages to the archive. All 1,187 module files
matched the commit. The bridge reported 24 mappings without drift at the
check. Exit 0, empty stdout and one `verify / wsl2 / SUCCESS / bridge_verified`
event on stderr confirmed the guarded guest dispatch.

Windows blocked a separate session inspection from the WSL network share
under `RemoteSigned`. The execution policy stayed in place. The temporary
files were removed and N26 was stopped.

### Windows wrapper check for #567

On 2026-12-21, a Windows-local NTFS checkout and an N26 ext4 checkout
shared disposable test commit `1d30b828534db5ec0b98f10c8764d568835d6236`
(tree `cef705046fc576c889c8b99821566308a90b4161`). The commit used
`dd9293e5` plus the ten reviewed task files. Both worktrees were clean.
The commit existed only in the temporary test copies.

| Guest state | `-DryRun` | `-Diagnose` |
|---|---|---|
| Stopped | 0 | 1 at the running-state check. N26 stayed stopped. |
| Running | 0 | 0 with the expected commit, 24 bridge mappings and no drift. |

The test reused existing Python dependencies through temporary package
links and copied only the four verified binding files. It exercised the
wrapper and guest handoff under `RemoteSigned`. Editable installation,
provisioning and application availability were outside this check.
Both temporary checkouts were removed. N26 briefly appeared running
after termination, then four consecutive observations showed it stopped.
The cause of that transition is unknown.

## Run order

| Where | Command or script | Boundary |
|---|---|---|
| Guest before preparation | [access_runtime.py](access_runtime.py) with `--prepare-binding` | Preview the module assets, then stage them with `--apply` |
| Windows owner after bridge preparation | [windows_session.ps1](windows_session.ps1) with `-Distro` | Inspect, hold a foreground session, or opt into a per-user logon task |
| Guest deployment | [Experimental host verification](#experimental-host-verification) | Use the same reviewed checkout and protected environment |
| Guest after deployment | [access_runtime.py](access_runtime.py) with `--ca-sha256` | Check ownership, provision the two units and optionally initialize the dedicated test CRL |
| Windows owner | [windows_access.ps1](windows_access.ps1) | Verify both SHA-256 values, install missing approved trust with `-Apply`, check HTTPS |

Use the [guest commands](../../documentation/handbook/04-operations/manuals/wsl2-service-access.md#4-guest-forwarding)
and [Windows commands](../../documentation/handbook/04-operations/manuals/wsl2-service-access.md#5-trust-and-revocation)
in order. Both tools default to inspection. The guest export is public
material only. No native Linux entry point calls these scripts.

## WSL-06 bridge decision

[Issue #571](https://github.com/MatthiasBurger-Coder/Tiny-Swarm-World/issues/571)
uses the current verified #569 guest. The
[historical tree](https://github.com/MatthiasBurger-Coder/Tiny-Swarm-World/tree/f57d30553475b1ab415429359e0e712ea7a0950a)
provides provenance. All runtime inputs come from this checkout.

| Historical member | Decision |
|---|---|
| `host-bindings.json` | Retain the [manifest](bridge/host-bindings.json) and relative paths under a private staging root. Never set a repository-wide default. |
| `tws-wsl-bridge.ps1` | Revise the [bridge](bridge/modules/tsw_windows_wsl/bootstrap/tws-wsl-bridge.ps1) for loopback only. Refuse existing bridge firewall rules, preserve scheduled tasks and validate old proxy ownership before publishing a new address. |
| `tws-wsl-bridge-service.ps1` | Retain the [service loop](bridge/modules/tsw_windows_wsl/bootstrap/tws-wsl-bridge-service.ps1) and protected installed bundle. |
| `tws-wsl-bridge.config.json` | Replace automatic distro selection and wildcard binding with [generated configuration](access/binding.py) for the named guest. |

Use the [preparation procedure](../../documentation/handbook/04-operations/manuals/wsl2-service-access.md#2-prepare).
Never invoke the payload directly. Earlier N26 state needs owner review.
The #573 handoff consists of the staged `TSW_HOST_BINDINGS_PATH`, selected
guest and matching revision after a fresh successful `--check`. Repeat
the check whenever the guest address changes. Clean Windows HTTPS and
restart qualification remain open.

## Verification

Run the same planner contracts as CI with PowerShell 7.3+ and Pester 5.
The tests use fake adapters and invoke only preview and rejected modes
through the entry script. They need no WSL installation.

```powershell
Invoke-Pester -Path ./modules/tsw_windows_wsl/tests/Setup.Tests.ps1
Invoke-Pester -Path ./modules/tsw_windows_wsl/tests/Bridge.Tests.ps1
```

From the repository root in the dedicated Noble guest, use the protected
access environment from the [service access manual](../../documentation/handbook/04-operations/manuals/wsl2-service-access.md) for the access tests. Use
the project environment for the experimental entry tests.

```bash
/opt/tsw-wsl-access-1/bin/python3 -B -m unittest modules.tsw_windows_wsl.tests.test_wsl_access modules.tsw_windows_wsl.tests.test_access_runtime
.tiny-swarm-world/install-venv/bin/python -B -m unittest modules.tsw_windows_wsl.tests.test_experimental modules.tsw_windows_wsl.tests.test_entry modules.tsw_windows_wsl.tests.test_stages modules.tsw_windows_wsl.tests.test_recovery
```

Check for skipped tests when the cryptography dependency is missing.
These tests do not install services or change Windows trust. Use the
checklist for live verification.

## Module boundaries

Use one checkout and record one Git revision for each integration run.

- Keep Windows preflight, distribution provisioning, bridge assets and their tests here.
- Use the public Linux entry points from the same checkout. Keep native preparation
  in [tsw_native_linux](../tsw_native_linux/) and shared lifecycle logic in
  [tsw_core](../tsw_core/). Native installation must work without Windows tooling.
- Keep generated bindings, credentials and machine-specific state out of Git.

Start with [WSL-01](https://github.com/MatthiasBurger-Coder/Tiny-Swarm-World/issues/566)
under the [Windows EPIC](https://github.com/MatthiasBurger-Coder/Tiny-Swarm-World/issues/565).
The [Ansible experiment](https://github.com/MatthiasBurger-Coder/Tiny-Swarm-World/issues/554)
has a separate adoption decision.

[Manual WSL2 baseline and retest procedure](WSL-01.md) records the deferred
decision and the shared Incus bridge conflict.

## Experimental host verification

The [scoped decision](../../documentation/handbook/02-architecture/arc42/09_decisions/adr-wsl-experimental-host.adoc)
allows an explicit Linux-side experiment for the prepared WSL2 service-access
fixture. Standard Classic setup retains its native-only binding.

Use the staged manifest and scripts from the [module binding](#wsl-06-bridge-decision),
the Classic port registry, an explicit distro and loopback addresses.
Keep the protected Windows service running. Use a clean candidate checkout,
its own editable Python environment, the staged preparation and preflight,
an authenticated terminal and the protected setup environment. From the
repository root, only with approval to create nodes and deploy services, run

```sh
PYTHONPATH=. python -m modules.tsw_windows_wsl --check
PYTHONPATH=. python -m modules.tsw_windows_wsl --live --approve-live
```

The module checks the WSL2 adapter and Windows bridge before setup or
recovery can create or resume an intent. `--check` runs only this read-only
verification. The live command repeats it automatically. Use this entry
instead of calling the native setup command inside WSL2.

Append `--recover` only for an existing operation on that same revision and
configuration. Never transfer an intent between revisions. Both host phases
inspect the bridge without refreshing or removing it. If blocked, check
the target, ownership, installed bundle, mappings and heartbeat before retrying.
Host verification makes no claim about application availability or logins.

The experimental command supplies the installer's default Docker secret
names for missing or empty Traefik certificate, key and dashboard references.
It preserves explicit names and restores the caller's environment on exit.
These are references to existing Docker secrets. No key material is exported
by this step.

For Windows acceptance, check the guest address targeted by portproxy after
the application has started. A loopback-only Incus listener needs a separate
forwarder. A `socat_missing_skipped` result leaves Windows access unverified.
The [first N26 experiment](WSL-01.md#n26-recovery-and-forwarding) used a
temporary 443 listener that blocked recovery. The later
[gateway-only relay](WSL-01.md#n26-https-and-distribution-restart--2026-12-20-utc)
keeps Incus alone on loopback 443. Do not layer the two solutions.
