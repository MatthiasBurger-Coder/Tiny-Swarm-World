# Classic | Command map

[Start here](../01-product/classic.md) · [Install](installation-flow.md) · [Update](changes.md) · [Recover](../04-operations/recovery.md)

Run from the installation checkout in a prepared Linux shell. Keep the original account, profile and infrastructure overrides. The default installation environment is separate from the developer environment.

```bash
source .tiny-swarm-world/install-venv/bin/activate
tiny-swarm-world --list-workflows
tiny-swarm-world host detect
tiny-swarm-world --service-profile service-access platform verify
```

If preparation reported another environment, use that interpreter instead. [./tsw](../../../tsw) delegates to [run.sh](../../../modules/tsw_native_linux/boostrap/run.sh) with the active Python. For example, `./tsw product version --json` uses the same vocabulary. From Windows use [PowerShell modes](user_guide/windows-preparation.md) for host actions.

## Decide before changing anything


```mermaid
flowchart TD
  A["What changed?"] --> B{"Only inspecting?"}
  B -->|Yes| C["Detect host, inspect versions, verify platform"]
  B -->|No| D{"Desired result"}
  D -->|Repair managed nodes| E["Reconcile"]
  D -->|Add a service| F["Preview selection"]
  D -->|Change versions| G["Preview update path"]
  D -->|Interrupted operation| H["Use its recovery record"]
  D -->|Discard environment| I["Check ownership and data loss"]
```

## Registered workflows

Prefix each entry with `tiny-swarm-world`. The table identifies the command family and its purpose. Required arguments depend on the target. An entry in the [registry](../../../modules/tsw_core/src/infrastructure/adapters/cli/registry.py) alone does not establish that a live operation is admitted for your installation.

| Command | Use it for | Effect or limit |
|---|---|---|
| `host detect` | Identify native Linux, WSL2 or an unsupported environment | Classification only |
| `host preflight` / `host verify` | Inspect host prerequisites or verify prepared state | Read-only, no deployment |
| `host prepare` / `host cleanup` | Prepare or remove owned host resources | Changes the host. Cleanup is destructive. Prefer the guided entry for installation. |
| `doctor network` | Locate a networking failure | Diagnose before repair |
| `network repair` | Target runtime, forwarding or Incus drift | Choose a target. Review the dry run before `--apply`. |
| `setup run` | Compose platform, artifacts and deployment | Selection preview and live execution have different requirements |
| `platform init` | Initialize managed infrastructure | Changes provider and runtime state |
| `platform verify` | Inspect managed platform state | Cannot prove application login |
| `platform reconcile` | Ensure managed provider nodes | Leaves stack image versions alone |
| `platform expose` | Expose published Swarm ports through the gateway | Changes network exposure |
| `platform repair-lxc-proxy-drift` | Remove stale direct proxies following profile reconciliation | Check ownership before changing listeners |
| `platform update` | Change one explicit stack/service image | Requires exact source and target. Recovery is scoped to the image. |
| `platform reset` / `platform destroy` | Reinitialize or tear down a disposable environment | Destructive alternatives. Neither pauses the environment. |
| `artifacts prepare` / `artifacts verify` | Prepare registry and image prerequisites or inspect readiness | Prefer the integrated setup workflow for first use |
| `deployment bootstrap` / `deployment apply` / `deployment verify` | Establish deployment access, apply stacks or check results | Bootstrap and apply mutate state. Verification inspects it. |
| `update --check` | Preview reviewed product releases and installed component transitions | Read-only. Add `--json` for compact output. |
| `update` | Preview a Classic release change | Use `--to` to choose among reviewed releases. Preserve the journal for recovery. |
| `update <service>` / `update --all` | Preview one installed application or an eligible batch | Inspect pins, dependencies and exclusions before `--live`. |
| `product version` / `product upgrade` | Inspect installed TSW or move to an admitted release | A product upgrade retains component images |
| `services list` / `services updates` | Inspect recorded selection and known candidates | Read-only. Candidates may be blocked. |
| `services add` / `services remove` | Extend a selection or preview removal | Addition can be live. Removal is preview-only. |
| `services update` | Plan selected component transitions | A candidate requires an eligible execution policy |
| `services migration-preview` / `services migration-check` | Inspect migration impact and admission | Neither migrates persistent data |

## On-demand updates

On native Linux, activate the prepared management environment and run
`tsw` from the installation checkout containing
`.tiny-swarm-world/installation/manifest.json`. An explicit
`TSW_REPOSITORY_ROOT` takes precedence. Keep the existing infrastructure
overrides. The management checkout also provides `./tsw` and the installed
`tiny-swarm-world` entry point. On Windows, use the
[PowerShell launcher](../04-operations/manuals/wsl2-service-access.md#on-demand-updates-from-windows).

```bash
tsw update --check --json
tsw update
tsw update swagger --preview
tsw update --all --preview
```

Use `--check` alone or followed by `--json`.
The check reads the installation inventory and local catalog. It contacts
the official release source for eligible product previews. Exit 0 means the
product previews resolved. Inspect each component status separately.
Exit 1 indicates an unavailable or unsupported product preview or an
inventory problem. Local component results remain visible when release
verification is unavailable. Invalid arguments return 2.

### Choose and approve a change

* **Classic** — `tsw update` previews the unique eligible release. With
  multiple targets, choose one reviewed tag with `--to`. See
  [release selection and recovery](user_guide/product-upgrades.md#select-and-resume-a-product-update).
* **One application** — use the installed service ID. For one service,
  `--to` selects a catalog target ID. A candidate image still needs an
  execution grant. For example, `tsw update jenkins` explains the missing
  backup and migration support before making any change. Portainer live
  updates require the dedicated cold backup and recovery workflow.
* **Batch** — `--all` considers only the recorded installation. It takes
  neither a service ID nor a target. Review `exclusions`, the dependency
  order and exact image changes. An empty eligible set blocks execution.
  This command does not patch the OS or upgrade Classic.

Review affected services, downtime and recovery limits. For a qualified
selection, repeat the request with `--live` in place of `--preview` and
confirm the displayed plan. For example, `tsw update swagger --live`
requests a single change. Use `--live --approve-live` only after explicit
approval for unattended execution. `--json` makes the result compact.
Live commands send the approval preview to standard error.

### Interrupted application updates

If a stage fails, inspect the reported stages and completed changes.
Keep the journal and the original selection. A replay uses the recorded
pins. A verified repeat can return `no_op`. If recovery is offered,
preview it with the original service ID or `--all`, for example
`tsw update --all --recover --preview`. Omit `--to`. Check the reverse
order and original image digests before using `--recover --live`.
Image rollback cannot restore persistent data. If the journal, pins
or runtime cannot be verified, preserve the current state and investigate
before retrying.

For exact arguments see [daily use](user_guide/usage.adoc#daily-operation), [network preparation](user_guide/network-preparation.md), [Jenkins migration](user_guide/jenkins-home-migration.md) and [live operation classifications](../04-operations/system/live-operation-surfaces.adoc). When a command refuses an action, resolve the reported condition before adding any approval flag.
