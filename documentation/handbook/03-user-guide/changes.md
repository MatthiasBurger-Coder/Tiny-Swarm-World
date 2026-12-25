# Classic | Add a service or change a version

[Command map](commands.md) · [Recovery](../04-operations/recovery.md)

## Read the installed state first

```bash
tiny-swarm-world product version --json
tiny-swarm-world services list --json
tiny-swarm-world services updates --json
```

Run these commands in the prepared Linux installation context. Record the manifest identity, profile, component versions and target. If adoption is required, [resolve the missing manifest](../01-product/contracts/installation-manifest.md) before planning changes. Git HEAD alone cannot identify the installed release.


```mermaid
flowchart TD
  A["What should change?"] --> B{"Target"}
  B -->|TSW itself| C["product upgrade"]
  B -->|New application| D["services add"]
  B -->|Installed application| E["services update"]
  B -->|One explicit image| F["platform update"]
  C --> G{"Eligible preview?"}
  D --> G
  E --> G
  F --> G
  G -->|No| H["Keep current state and read refusal"]
  G -->|Yes| I["Review data safety and approval"]
  I --> J["Apply supported operation and verify"]
```

## Select applications


```mermaid
flowchart TD
  A["New setup or existing selection"] --> B["Resolve requested services"]
  B --> C["Add required dependencies"]
  C --> D["Check Incus and Portainer foundation"]
  D --> E{"Accept proposed selection?"}
  E -->|No| F["Stop with no live changes"]
  E -->|Yes| G["Apply eligible plan and verify"]
  G --> H["Record resolved selection"]
```

For example, Jenkins also needs Nexus. Portainer is the managed foundation and Incus is a host prerequisite. Choose one preview for the intended operation.

```bash
tiny-swarm-world setup run --minimal --preview
tiny-swarm-world setup run --services jenkins,sonarqube --preview
tiny-swarm-world services add --services swagger --preview
```

The first two previews concern a new installation. Only the last one extends an existing selection. Omitting an application does not uninstall it. Follow the [selection procedure](user_guide/selective-setup.md) for live consent and persistence.

## Update eligibility

| Task | Supported boundary | Where to continue |
|---|---|---|
| Upgrade TSW on native Linux | Prepared Git transitions include the historical 0.4.0 → 0.5.0 pair and the official 0.5.0 source to reviewed RC-6 targets. A 0.6.2 installation cannot simply use that source rule to reach 0.6.3. | [Management checkout and recovery](user_guide/product-upgrades.md) |
| Upgrade TSW under WSL2 | The Windows wrapper accepts the pinned historical 0.4.0 → 0.5.0 pair. The successor list is empty. A matching package version alone is insufficient. | [WSL handoff](../04-operations/manuals/wsl2-service-access.md#product-upgrade-on-wsl2) |
| Update a catalog service | Traefik 3.7.4 → 3.7.5 and Swagger UI 5.32.6 → 5.32.7 are candidates awaiting current-runner qualification. A blocked preview is a valid result. | [Component policy](user_guide/component-updates.md) |
| Replace one stack image | An explicit source/target pair can be verified and applied under the platform contract. Preserve desired configuration and a separate data backup. | [Image transition](user_guide/usage.adoc#image-transition) |

For a component preview use `tiny-swarm-world services update --services swagger,traefik --preview --json`. A Jenkins update cannot be inferred from that example. Check [Jenkins home migration](user_guide/jenkins-home-migration.md) before changing its image.

## After a change

Check the installed identity, tasks, HTTPS route, login and one known data item. A repeated successful action should report the existing result where supported. If execution stops, keep the original journal and use recovery for that operation. An image rollback does not roll back a database. Never use a Git pull, platform reset or a new installation to bypass a failed eligibility check.
