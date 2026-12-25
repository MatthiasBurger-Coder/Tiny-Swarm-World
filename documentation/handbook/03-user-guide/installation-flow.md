# Installation | Which command runs where?

[Task index](../01-product/classic.md) · [Windows guide](user_guide/windows-preparation.md) · [Recovery](../04-operations/recovery.md)

## Native Ubuntu

Use an ordinary sudo-capable user, an interactive terminal and a trusted Git checkout on native Linux storage. The [quick start](user_guide/installation.adoc#native-linux-quick-start) lists Ubuntu releases, capacity requirements and checkout permissions.


```mermaid
flowchart TD
  A["./setup_linux.sh --dry-run"] --> B{"Preview result"}
  B -->|Host blocker| C["Resolve ownership, capacity or port conflict"]
  C --> A
  B -->|Preparation offered| D["./setup_linux.sh"]
  B -->|PLAN_READY| D
  D --> E["Review host changes and approve preparation"]
  E --> F{"Login or restart required?"}
  F -->|Yes| G["Return to the same checkout and resume"]
  F -->|No| H["Review deployment plan"]
  G --> H
  H -->|Approve| I["Install or reconcile"]
  I --> J["Verify access from the browser host"]
```

| Run from the repository root | Use when | What it establishes |
|---|---|---|
| `./setup_linux.sh --dry-run` | Before changing a host | Shows blockers, pending preparation or an admitted plan. No deployment. |
| `./setup_linux.sh --preflight` | Checking a prepared host | Checks prerequisites. A pass cannot prove service availability. |
| `./setup_linux.sh` | Installing the standard service-access profile | Requests consent for preparation and deployment. Keep the terminal open for sudo. |
| `./setup_linux.sh --resume` | The report identifies an unfinished operation | Rechecks the original host, checkout, profile and checkpoint. Follow any reported package repair first. |

A plain rerun with pending work can request explicit resume. Do not delete the checkpoint. If the installer completed but a URL failed, [diagnose access](../04-operations/service-paths.md#browser-route) first.

## Windows 11

Start in PowerShell 7.3 or later at the Windows checkout. Use the [twelve-mode guide](user_guide/windows-preparation.md) to choose each stage. The Linux quick start above belongs to a native host. In WSL the Windows wrapper passes the selected guest to Linux preparation and the shared installer.

## When is setup finished?


```mermaid
flowchart TD
  A["Installer reports completion"] --> B{"Nodes and replicas ready?"}
  B -->|No| C["Inspect Incus and Swarm"]
  B -->|Yes| D{"HTTPS works on the client?"}
  D -->|No| E["Check routing and CA trust"]
  D -->|Yes| F{"Expected account can sign in?"}
  F -->|No| G["Check credential source and application"]
  F -->|Yes| H["Service usable by this operator"]
```

For example, a redirect from Jenkins confirms that a web endpoint answered. Only an authenticated request confirms the account works. Check each required service from the intended client. [Verification commands](user_guide/installation.adoc#verify-installed-runtime)
