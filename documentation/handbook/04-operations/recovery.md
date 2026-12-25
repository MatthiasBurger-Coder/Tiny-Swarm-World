# Recovery | Find the last successful step

[Platform checks](../03-user-guide/commands.md) · [Detailed symptoms](../03-user-guide/user_guide/troubleshooting.adoc#first-response) · [State and idempotency](system/idempotency-recovery.adoc)

Preserve the original checkout, user, profile, configuration, logs and journal. Record the first failed phase and exit code. Inspect before repeating an operation.


```mermaid
flowchart TD
  A["Operation stopped"] --> B{"Did deployment start?"}
  B -->|No| C["Resolve the reported prerequisite"]
  B -->|Unknown| D["Read checkpoint and installer evidence"]
  B -->|Yes| D
  D --> E{"Installer committed?"}
  E -->|Yes| F["Reconcile wrapper and verify access"]
  E -->|Pending| G["Resume the original operation"]
  E -->|Conflicting state| H["Preserve data and inspect ownership"]
  C --> I["Repeat the relevant preview"]
  G --> J["Verify nodes, tasks and login"]
  F --> J
```

| Situation | First action | Avoid |
|---|---|---|
| Windows feature change requires a reboot | Save work, restart when approved, rerun `-Preflight` | Importing another distribution |
| Linux package transaction interrupted | Inspect `dpkg --audit` and resolve pending configuration | Deleting the setup record |
| Guided native operation interrupted | Return to the same checkout and use `./setup_linux.sh --resume` with the original profile | Switching release or user mid-recovery |
| Windows handoff interrupted | Use the [same target](../03-user-guide/user_guide/windows-preparation.md#3-select-the-target-and-run-one-stage-at-a-time) with `-Diagnose`, then `-Resume` when appropriate | Repeating deployment after installer completion |
| Pending Windows recovery action | Review `-Repair` against the original state before typing `recover` | Approving an unfamiliar target |
| Product activation interrupted | Preserve both Git checkouts and follow [release recovery](../03-user-guide/user_guide/product-upgrades.md) | Pulling a new revision or downgrading in place |
| Failed image rollout | Inspect the original stack and service. Preview [image recovery](../03-user-guide/user_guide/usage.adoc#image-transition). | Treating an image rollback as a data restore |

## When the dashboard is unavailable


```mermaid
flowchart TD
  A["Dashboard unavailable"] --> B{"Incus nodes running?"}
  B -->|No| C["Inspect provider and resource limits"]
  B -->|Yes| D{"Swarm replicas ready?"}
  D -->|No| E["Inspect failing service and dependencies"]
  D -->|Yes| F{"HTTPS reaches the service?"}
  F -->|No| G["Trace listener, forwarding and TLS"]
  F -->|Yes| H["Check account and application permissions"]
```

Run in the prepared Linux host or guest. Replace the example manager name if your installation uses a different one.

```bash
incus list --format compact
incus exec swarm-manager -- docker node ls
incus exec swarm-manager -- docker service ls
```

Compare with [the client route](service-paths.md#browser-route). A running container does not establish that the service is ready. A certificate error is a different failure from a rejected login.

## Before destructive work

A checkpoint records progress. A manifest records identity. Neither is a restorable copy of service data. Confirm ownership, back up configuration, protected secrets and persistent service data using the appropriate service procedure, and verify restoration separately. If recovery is uncertain, stop before reset or destroy. [Disposable environment rules](../03-user-guide/user_guide/usage.adoc#reset-or-destroy-a-disposable-environment)
