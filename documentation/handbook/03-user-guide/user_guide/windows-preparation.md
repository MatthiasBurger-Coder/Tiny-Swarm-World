# Windows 11 | Set up a dedicated WSL2 environment

[Installation overview](../installation-flow.md) · [Full WSL2 checklist](../../04-operations/manuals/wsl2-service-access.md) · [Wrapper source](https://github.com/MatthiasBurger-Coder/Tiny-Swarm-World/blob/2d61fc2fe489c65f95a70b5241166f3dd2572e8b/setup_wsl.ps1)

This experimental path uses PowerShell 7.3+, a Windows Git checkout and a dedicated Ubuntu WSL2 distribution in NAT mode. Use the Windows account that owns the distribution. See the [guided start](installation.adoc#wsl2-installation) for the development checkout. The explicit modes below remain available for staged operation.

## Quickstart for RC11

Use the [RC11 checkout](https://github.com/MatthiasBurger-Coder/Tiny-Swarm-World/tree/2d61fc2fe489c65f95a70b5241166f3dd2572e8b) on both sides. The earlier Windows service bridge uses a different binding. Check the [qualified revisions and limits](../../07-evidence-release/results.md#windows-11-and-wsl2-rc11) first. On a new PC complete steps 1–3 through `-PrepareLinux`, including the [protected configuration and live bridge checks](../../04-operations/manuals/wsl2-service-access.md#staged-installation-draft).

For a prepared guest, run this single command from the matching Windows checkout in the owner's interactive PowerShell session. Substitute the actual staged path.

```powershell
.\setup_wsl.ps1 -Distro TSW-Ubuntu -LinuxUser tswoperator -Repository /home/tswoperator/Tiny-Swarm-World -Install
```

Review the dry run and type `yes` to deploy. After an interruption use `-Resume` before any retry. After reboot, sign back in as the same owner, repeat preflight and inspect the session before starting anything manually.

## 1. Check Windows

```powershell
.\setup_wsl.ps1 -Preflight
.\setup_wsl.ps1 -PlanResources
```

Read each result before continuing. These commands do not install Ubuntu. Resolve preflight blockers before relying on a plan.


```mermaid
flowchart TD
  A["Windows preflight"] --> B{"Missing prerequisite?"}
  B -->|Yes| C["Approve one Windows feature"]
  C --> D["Restart if requested"]
  D --> A
  B -->|No| E["Review resources and global impact"]
  E --> F{"Verified TSW guest exists?"}
  F -->|No| G["Provision dedicated Ubuntu"]
  F -->|Yes| H["Verify owner and existing target"]
  G --> I["Stage checkout and binding"]
  H --> I
  I --> J["Preview and prepare Linux"]
  J --> K["Install with confirmation"]
  K --> L["Test from Windows"]
```

### Capacity plan and resource overrides

Review the proposed allocation with other WSL users. If a global change is approved, verify the effective limits after a coordinated WSL restart before continuing.

| Host mode | When to use it | Side effect |
|---|---|---|
| `-Preflight` | Inspect requirements before and after a reboot | Reads Windows readiness and reports blockers |
| `-EnableFeatures` | A missing feature is identified and approved | With `-ApproveFeatures` in an elevated console, requests one prerequisite. Return to preflight after the requested restart. |
| `-PlanResources` | Check RAM, CPU and storage | Preview by default. `-ApproveGlobalConfig` can affect other distributions. Review and coordinate first. |
| `-Provision` | Create or verify the managed guest | Requires `-ApproveProvision` and approved image identity. Never adopt a personal distribution. |

## 2. Prepare the guest

For a new guest use the [approved Ubuntu import procedure](https://github.com/MatthiasBurger-Coder/Tiny-Swarm-World/blob/2d61fc2fe489c65f95a70b5241166f3dd2572e8b/modules/tsw_windows_wsl/README.md#dedicated-guest-569). It targets Ubuntu 24.04 amd64, `TSW-Ubuntu` and `tswoperator`. Supply a trusted local rootfs tar and the independently verified publisher digest. Use an interactive console with standard input and error attached. Enter the new password twice at the guest prompts, then confirm it once for sudo. Typed characters stay hidden. Stop if the prompts are missing. Return to an ordinary console after feature activation.

```powershell
$image = Read-Host 'Local Ubuntu WSL rootfs tar path'
$digest = Read-Host 'Publisher-verified lowercase SHA-256'
.\setup_wsl.ps1 -Provision -ApproveProvision -UbuntuImage $image -UbuntuSha256 $digest
```

Keep the guest running. [Stage the Linux checkout](../../04-operations/manuals/wsl2-service-access.md#stage-the-linux-workspace) on Linux storage at the same reviewed revision as Windows. [Prepare Node.js and the binding](../../04-operations/manuals/wsl2-service-access.md#2-prepare) for this target. The owner session launches the HTTP/2 bridge over WSL standard streams. Reserve all 24 loopback ports for this process. Do not copy another machine's binding.

## 3. Select the target and run one stage at a time

Replace the repository path with the actual staged checkout. Use the same values through installation and recovery.

```powershell
$target = @{
    Distro = 'TSW-Ubuntu'
    LinuxUser = 'tswoperator'
    Repository = '/home/tswoperator/Tiny-Swarm-World'
}
.\setup_wsl.ps1 @target -DryRun
```

Append **one** mode to `.\setup_wsl.ps1 @target`. Wait for each result.

| Mode | Purpose | Continue when |
|---|---|---|
| `-DryRun` | Validate input and display the intended sequence | The values are correct. This makes no Git, Windows or guest inspection. |
| `-PreviewLinux` | Inspect actual Linux prerequisites in the running guest | Every proposed change is understood |
| `-PrepareLinux` | Apply approved package, Incus and networking changes | Re-login if group membership changed and repeat the preview |
| `-Install` | Verify session, target, preflight and preview, then ask for deployment consent | Installer completion is recorded. Verify from the Windows browser. |
| `-Diagnose` | Identify the failing host, guest, bridge or service | Follow the [first failing hop](../../04-operations/manuals/wsl2-service-access.md#3-locate-the-failed-hop). Add `-SanitizedReport` for JSON. |
| `-Resume` | Reconcile an interrupted handoff against the original journal | A committed result is recognized or an outstanding action is identified |
| `-Repair` | Review a pending repair | Type `recover` only for the displayed action after checking ownership |
| `-Update` | Request a reviewed product transition with additional parameters | Follow the [specific transition procedure](../../04-operations/manuals/wsl2-service-access.md#product-upgrade-on-wsl2). This mode cannot fetch a generic latest release. |

Exit 0 refers to the selected operation. Exit 1 requires inspection, including after a feature request. Exit 2 indicates invalid planner input. Exit 3 indicates an unavailable transition. Guest stages can return their own codes, including 130 for declined deployment.

## 4. Check the client

From Windows, expect trusted HTTPS and HTTP 200 at [service access](https://service-access.tsw.local/), [Portainer](https://portainer.tsw.local/), [Nexus](https://nexus.tsw.local/) and [Infisical](https://infisical.tsw.local/) for the tested selection. An unauthenticated [Traefik](https://traefik.tsw.local/) request should return 401.

Follow the installation report to the protected credential file in the private Linux checkout. Use the [service directory](../../04-operations/service-paths.md) to identify each account. Keep values out of shell history, screenshots and reports. Sign in, verify a non-sensitive data marker and repeat after restart.
