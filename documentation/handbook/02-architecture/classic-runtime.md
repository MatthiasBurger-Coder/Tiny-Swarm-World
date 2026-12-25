# Classic | From command to running services

[Choose a task](../01-product/classic.md) · [arc42 sections](arc42.adoc) · [Command reference](../03-user-guide/commands.md)

## Host boundary


```mermaid
flowchart TD
  N["Native Ubuntu terminal"] --> L["setup_linux.sh"]
  W["Windows PowerShell"] --> P["setup_wsl.ps1"]
  P -->|Select and verify| G["Named Ubuntu WSL2 guest"]
  G --> S["stages.py"]
  L --> A["guided_setup.py"]
  A --> H["Linux preparation"]
  S --> H
  H --> I["Shared installer"]
  I --> C["Classic setup workflow"]
```

Arrows show responsibility across phases. On Windows the operator invokes each phase separately. A Windows preflight never installs Linux packages. The Linux controller runs outside the managed nodes on both platforms.

| Entry or function | Why it runs | Boundary |
|---|---|---|
| [setup_linux.sh](../../../setup_linux.sh) → [native bootstrap](../../../modules/tsw_native_linux/boostrap/setup_linux.sh) | Check profile, host, permissions and Python availability | Passes the selected mode to the guided adapter |
| [guided_setup.apply](../../../modules/tsw_core/src/infrastructure/adapters/guided_setup.py) | Lock the operation, reconcile prior state, preview and request consent | A verified committed installation goes to the completion report without redeploying |
| [New-TswSetupPlan / Invoke-TswSetupPlan](../../../modules/tsw_windows_wsl/setup_plan.ps1) | Validate one mode and dispatch it to Windows adapters | Host checks, resource planning and provisioning can precede guest access |
| [Get-TswGuestArguments](../../../modules/tsw_windows_wsl/setup_adapters.ps1) | Pass the selected guest, account, checkout and revision | Reject a different target before Linux mutation |
| [stages.main](../../../modules/tsw_windows_wsl/stages.py) | Verify the staged environment, reconcile pending state and run the selected phase | Installation checks preflight and preview before explicit approval |
| [install.sh](../../../install.sh) | Enter the common installer from a prepared checkout | Normal setup preserves existing managed state. Reset requires a separate destructive decision. |

## Code boundaries


```mermaid
flowchart TD
  CLI["CLI parser and dispatcher"] --> ROOT["Composition root"]
  ROOT --> UC["Application use case"]
  UC --> D["Domain rules"]
  UC --> PORT["Application port"]
  ROOT --> AD["Infrastructure adapter"]
  AD -. implements .-> PORT
  AD --> EXT["Incus, Docker, HTTP or files"]
```

Read solid arrows as calls or construction. The dotted arrow points from the concrete implementation to its interface. A new host integration belongs in an adapter. Version compatibility belongs in domain policy.

| Source | Responsibility |
|---|---|
| [CLI registry](../../../modules/tsw_core/src/infrastructure/adapters/cli/registry.py) | Declare supported names and mutation flags |
| [Dispatcher](../../../modules/tsw_core/src/infrastructure/adapters/cli/dispatcher.py) | Handle early inspection, selection and lifecycle commands, enforce applicable consent and route requests |
| [Composition](../../../modules/tsw_core/src/infrastructure/composition.py) | Build the services required by the selected workflow |
| [Platform semantics](../../../modules/tsw_core/src/application/services/platform/workflow/semantics.py) | Distinguish verification, convergence and destructive actions |
| [Product policy](../../../modules/tsw_core/src/domain/lifecycle/product_upgrade.py) | Decide which source and target identities can participate in an upgrade |

## Deployment topology


```mermaid
flowchart TD
  H["Ubuntu host or WSL2 guest"] --> I["Incus"]
  I --> M["Manager · Docker Engine"]
  I --> W1["Worker 1 · Docker Engine"]
  I --> W2["Worker 2 · Docker Engine"]
  M -->|Schedules tasks| W1
  M -->|Schedules tasks| W2
  M --> S["Swarm services"]
  P["Portainer"] -->|Deploys stacks| S
  T["Traefik"] -->|Routes HTTPS| S
```

The three nodes share one physical host. Worker replicas cannot protect against loss of that host. Portainer and Traefik are workloads shown by role. Actual task placement follows stack constraints. [Follow a browser request](../04-operations/service-paths.md#browser-route) separately from a deployment request.

## Installation sequence


```mermaid
sequenceDiagram
  participant O as Operator
  participant A as Host adapter
  participant I as Installer
  participant S as Swarm
  participant V as Access checks
  O->>A: Select target and inspect prerequisites
  A->>I: Check prepared host and installation state
  alt Existing committed result during recovery
    I-->>A: Return verified completion
  else Change required
    A-->>O: Show plan and request approval
    O->>A: Approve this plan
    A->>I: Recheck target and apply
    I->>S: Prepare nodes, artifacts and selected services
    S-->>I: Return observed state
    I-->>A: Record installation result
  end
  O->>V: Verify routes and sign in from intended client
  V-->>O: Report access separately
```

A refused plan ends before deployment. An interruption can leave the wrapper behind the installer. [Check both records](../04-operations/recovery.md) before repeating work. The workflow never treats an HTTP response as proof of authenticated access.
