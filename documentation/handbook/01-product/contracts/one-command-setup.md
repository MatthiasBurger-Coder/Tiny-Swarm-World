# Guided setup | Entry points, consent and recovery

[Installation diagram](../../03-user-guide/installation-flow.md) · [Prerequisites](bootstrap.md) · [Recovery](../../04-operations/recovery.md)

| Platform | Current interface | Limit |
|---|---|---|
| Native Ubuntu | `./setup_linux.sh` | Interactive preparation and install approvals. Minimal and custom guided selections are planning-only. |
| Windows 11 | `.\setup_wsl.ps1 -Preflight` followed by [explicit modes](../../03-user-guide/user_guide/windows-preparation.md) | A missing or conflicting mode is rejected. Windows host approval does not grant Linux deployment consent. |

[Issue #647](https://github.com/MatthiasBurger-Coder/Tiny-Swarm-World/issues/647) tracks the proposed Windows default. Do not treat the original [UX-01 design](https://github.com/MatthiasBurger-Coder/Tiny-Swarm-World/issues/489) as an executable command list.

## Native handoff

With Git available in a trusted checkout, `./setup_linux.sh` delegates to the
existing Ubuntu preparation command, previews ordinary installation and requests
separate consent before invoking `./install.sh`. Both stages use the same
checkout and compatibility preset. Preparation keeps its stage-specific consent
and the installer keeps its live approval. Preparation failure or a required
login refresh stops before installation. After the requested login refresh,
review the plan, then add `--resume` to the same setup command.

Delivered recovery and apply flags are `--help`, `--preflight`, `--dry-run`,
`--resume`, `--profile default|service-access` and `--verbose`. The default is
`service-access`. UX-05 also exposes read-only selection previews for minimal
and custom profiles.
Read-only modes stop at the first prerequisite blocker and display the plans
the delegated commands can observe at that stage. Apply requires an interactive
ordinary-user terminal. Privileged preparation commands may require `sudo -v`
in the same terminal. An existing headless override can prevent the installer
from reading live approval.

## Native recovery

The guided handoff uses the existing bootstrap storage adapter and leaves owner
checkpoints, protected configuration backups and install logs with their
original stages. It records mutating stage intent before delegation. Resume
uses the same checkout and compatibility preset, verifies checkpoint identity,
runs preparation inventory and requires fresh consent. A verified preparation
stage is a no-op on repeat. Installation rechecks effective configuration,
observed port state and the lifecycle manifest/journals after consent. An
interrupted scoped installation can enter its existing lifecycle recovery
path. For unfinished scoped creation, the installer and runtime preflights
recognize the recorded manager's socket reservations only after the exact
Incus listener ownership checks pass. That evidence is bound to consent.
Service readiness remains a separate check. An interrupted legacy installation with uncertain effects blocks guided
replay pending operator review of managed runtime ownership.

If the scoped installer committed before the wrapper saved success, resume
checks the original manifest and journal, then verifies the retained Incus
scope and deployed Swarm selection. When those checks match, the wrapper
records success under its existing lock without prompting or deploying again.

Fresh or repeated installation delegates to existing guarded reconciliation.
On repeat, preflight checks occupied proxy ports against the completed
installation's persisted profile and current Incus listener ownership.
Scoped Swarm reconciliation skips a stack deploy when the current Compose
inputs, transferred assets and observed Swarm definitions match its protected
deployment record.
Install-wide no-op, authenticated service access and release qualification
require separate runtime evidence. Protected records use checkout/host/account
and profile identity. Read-only modes inspect state without creating evidence
or taking a mutation lock. See the installation guide for operator commands.

## Guided completion report

After regular installation and committed recovery, setup reports installation
completion independently of service access. It checks published URLs and
health targets from the committed service selection using HTTP from the setup
host and system trust for HTTPS. A successful HTTP response verifies that
specific URL or health target. Redirects, access controls and unavailable
responses have separate outcomes. Browser access and authenticated operations
require their own checks. The report prints the credential source reference
and protected checkpoint path. A report failure or timeout leaves the
installation completion checkpoint intact. Use the displayed read-only
retry command to collect the report again.

## Windows handoff and recovery

The PowerShell planner selects one operation. Preflight and resource planning run on Windows. The staged Linux path binds the distribution, ordinary user and checkout to the reviewed revision. A dry run validates input. A Linux preview checks prerequisites inside the running guest.

Preparation owns package, Incus and network approvals. The installation stage verifies the session, runs installer preflight and preview, requests interactive consent and checks the target again. If the Windows handoff stops, distinguish wrapper status from the Linux manifest and journal. Resume verifies the same target. Repair requires approval for the displayed pending action.

## Completion boundary

Report the operation that finished. A successful preview, verified installation, reachable route and authenticated service are four separate observations. Use [release evidence](../../07-evidence-release/results.md) for the scope of previous acceptance. The [lifecycle contract](lifecycle.md) governs upgrades.
