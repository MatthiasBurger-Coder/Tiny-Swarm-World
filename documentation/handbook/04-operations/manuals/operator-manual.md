# Operator Manual

[Product Handbook](../../../README.adoc) / [Part 4: Operations](../README.adoc)

Start with the [command map](../../03-user-guide/commands.md), [service directory](../service-paths.md)
or [recovery decisions](../recovery.md). Run Linux commands from the prepared installation checkout.
Windows host commands require PowerShell and the Windows checkout.

| Task | Instructions | Effect |
|---|---|---|
| First installation | [Installation guide](../../03-user-guide/user_guide/installation.adoc) | Guided preparation and installation with separate approvals. |
| Windows test PC | [WSL2 checklist](wsl2-service-access.md) | Stage the binding, check the guest and verify HTTPS before and after restart. |
| Open services and sign in | [Service access and login](../../03-user-guide/user_guide/usage.adoc#open-the-services) | Uses the configured routes and effective credentials. |
| Inspect an installation | [Daily operation](../../03-user-guide/user_guide/usage.adoc#daily-operation) | Read-only platform verification. |
| Reconcile or recover | [Daily operation](../../03-user-guide/user_guide/usage.adoc#daily-operation) | Explicitly changes managed state; preserves the distinction from fresh reset. |
| Diagnose a failure | [First response](../../03-user-guide/user_guide/troubleshooting.adoc#first-response) | Starts with the first failed phase and exit codes. |
| Change credentials | [Optional overrides](../../03-user-guide/user_guide/installation.adoc#operator-credential-overrides) | Supplies an explicit input; it is not an automatic rotation procedure. |

## Before the first live run

On native Ubuntu run `./setup_linux.sh --dry-run` and follow the guided plan.
On Windows use [the staged wrapper](../../03-user-guide/user_guide/windows-preparation.md).
Both paths prepare Linux before calling the shared installer. Docker runs
inside managed Incus containers. Repeat the relevant checks after a login
or reboot. Review [network ownership](../../03-user-guide/user_guide/network-preparation.md)
before approving new listeners.

An empty Incus project can still share a host network with another project.
Check that the configured node names and published ports are available across
that shared network. Stopped containers can retain their DNS names: a second
`swarm-manager` can therefore fail to start even when its project is empty.
Use an isolated prepared target or have the host operator resolve the ownership
conflict while preserving existing data before starting the installation.

On a dedicated WSL distribution, qualify the Windows bridge from that same
distribution and retain the Windows interoperability tools in the protected
runner's command search path. Follow the
[host preparation instructions](../../03-user-guide/user_guide/installation.adoc); a bridge
configuration selecting another distribution does not qualify the new target.

Use `platform verify` to inspect an existing installation first. A deliberate
reset is a separate, explicitly confirmed operation. The WSL2 access tools
preserve the installation journal and refuse conflicting identities.

## Credentials and evidence

The standard internal-test installation uses the
[credential catalog](../../02-architecture/arc42/08_configuration/internal-test-credential-catalog.md)
without a manually prepared password file. Overrides are optional and require
a protected Linux-native file/directory when file-based. Infisical bootstrap
login and synchronized service items are separate concerns.

Use the evidence path printed by your run. Redact diagnostics before sharing;
keep credentials, session tokens and private material out of reports.
For exposure policy or an incident, use the
[Security Manual](../../06-quality-security/manuals/security-manual.md).

## What is verified

Static preflight and local tests do not prove live service access. A usable
installation also needs successful platform verification and actual service
logins. See [what has been verified](../../07-evidence-release/results.md) for the applicable host and candidate.
Do not treat reset or reconcile as a product upgrade. For one reviewed image transition, use the
`platform update` preview/apply contract in the
[Usage guide](../../03-user-guide/user_guide/usage.adoc#daily-operation), or use its
`--recover` form for the last recorded rollback state.
