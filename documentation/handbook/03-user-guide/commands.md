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
| `product version` / `product upgrade` | Inspect installed TSW or move to an admitted release | A product upgrade retains component images |
| `services list` / `services updates` | Inspect recorded selection and known candidates | Read-only. Candidates may be blocked. |
| `services add` / `services remove` | Extend a selection or preview removal | Addition can be live. Removal is preview-only. |
| `services update` | Plan selected component transitions | A candidate requires an eligible execution policy |
| `services migration-preview` / `services migration-check` | Inspect migration impact and admission | Neither migrates persistent data |

For exact arguments see [daily use](user_guide/usage.adoc#daily-operation), [network preparation](user_guide/network-preparation.md), [Jenkins migration](user_guide/jenkins-home-migration.md) and [live operation classifications](../04-operations/system/live-operation-surfaces.adoc). When a command refuses an action, resolve the reported condition before adding any approval flag.
