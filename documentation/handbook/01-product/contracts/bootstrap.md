# Bootstrap contract | Host preparation and ownership

[Choose a setup path](../../03-user-guide/installation-flow.md) · [Guided installation](one-command-setup.md) · [Host boundaries](../../02-architecture/classic-runtime.md#host-boundary)

Preparation makes an existing host eligible for deployment. It does not create application accounts or prove that a browser can reach the services.


```mermaid
flowchart TD
  A["Read host and selected profile"] --> B{"Windows host?"}
  B -->|Yes| C["Check WSL features and resource plan"]
  C --> D["Verify named guest and staged checkout"]
  D --> E["Inspect Linux prerequisites"]
  B -->|No| E
  E --> F["Prepare packages and Python"]
  F --> G["Check Incus and account access"]
  G --> H["Prepare approved network changes"]
  H --> I["Recheck target and pass to installer"]
```

## Ownership and effects

| Boundary | Reads | May change after approval | Stop condition |
|---|---|---|---|
| Windows host | Features, available resources, registrations and pending restart | One requested feature, reviewed global WSL settings or owned guest import | Unresolved restart, insufficient resources or ambiguous ownership |
| WSL workspace | Selected account, Linux filesystem, Git identity and bridge inputs | Dedicated checkout and scoped binding | Mismatched source, untrusted files or unrelated target |
| Linux prerequisites | Ubuntu release, CPU, RAM, disk, package state and Python | Missing approved packages and installation environment | Unfinished package transaction or unsupported host |
| Incus | Daemon, user access, profiles, storage and networks | Approved missing prerequisites | Conflicting resources or login refresh required |
| Network | Bridge ownership, address range, kernel requirements, port availability | Reviewed forwarding and route configuration | Occupied listener or unknown ownership |
| Installer | Host readiness, effective profile, configuration and retained state | Selected Classic infrastructure and services | Plan changed or consent missing |

## Platform rules

Use the [Windows mode table](../../03-user-guide/user_guide/windows-preparation.md) for the exact approval switches. A global resource change affects other WSL distributions. An existing distribution name alone does not establish ownership. Stage the reviewed Windows bridge assets for this installation. The [access checklist](../../04-operations/manuals/wsl2-service-access.md) owns the explicit commands.

Use the [Linux quick start](../../03-user-guide/user_guide/installation.adoc#native-linux-quick-start) for resource floors and guided execution. The Linux preparation script is `modules/tsw_native_linux/boostrap/prepare_linux.sh`. Its separate checks are useful when diagnosing a blocked phase. Reuse an existing compatible Incus configuration and stop on conflicting state.

## Recovery boundary

Use the same account, host, checkout, profile and reviewed settings. Preserve protected backups before changing managed configuration. Recheck effective settings after a reboot or group membership change. A successful preparation check does not authorize deployment. A failed operation with uncertain effects requires inspection before replay.

Ordinary Linux and WSL2 installation reconcile without reset. The deprecated explicit WSL reset option remains a distinct destructive request under the [reconciliation decision](../../02-architecture/arc42/09_decisions/adr-wsl-install-reconciliation.adoc).

## Design references

- [Shared Ubuntu prerequisites](../../02-architecture/arc42/09_decisions/adr-shared-ubuntu-prerequisite-bootstrap.adoc)
- [Incus preparation](../../02-architecture/arc42/09_decisions/adr-explicit-incus-preparation.adoc)
- [Network scope](../../02-architecture/arc42/09_decisions/adr-scoped-bootstrap-network-preparation.adoc)
- [Original BOOT audit and tested revision](../../07-evidence-release/evidence/issue-462-bootstrap-completion-audit.md)

The audit describes an earlier implementation. Use the platform guides for current commands.
