# Release evidence | What has been demonstrated?

[Release process](release/release-process.md) · [Live validation](manuals/live-validation-manual.md) · [Traceability](traceability/traceability-matrix.md)


```mermaid
flowchart TD
  A["A test result is available"] --> B{"Same revision, profile and host context?"}
  B -->|No| C["Historical reference only"]
  B -->|Yes| D{"Same scenario and required observation?"}
  D -->|No| E["Record remaining coverage"]
  D -->|Yes| F{"Successful evidence available?"}
  F -->|No| G["Keep failure or missing result visible"]
  F -->|Yes| H["Credit that scenario only"]
```

## Read the scope before using a result

| Record | What it covers | Remaining boundary |
|---|---|---|
| [#516 · Native 0.6.3](https://github.com/MatthiasBurger-Coder/Tiny-Swarm-World/issues/516) | Prepared Ubuntu, installation after recovery, direct RC-5 upgrade, repeat and interrupted upgrade recovery on the tagged candidate | Does not qualify every checkout carrying the same package version |
| [#544 · Native quick start](https://github.com/MatthiasBurger-Coder/Tiny-Swarm-World/issues/544) | A prepared native host after scoped TSW reset with a documented resume | Fresh operating-system onboarding belongs to [#550](https://github.com/MatthiasBurger-Coder/Tiny-Swarm-World/issues/550) |
| [#577 · Windows regression](https://github.com/MatthiasBurger-Coder/Tiny-Swarm-World/issues/577) | Automated checks and scenario execution facilities | [#579](https://github.com/MatthiasBurger-Coder/Tiny-Swarm-World/issues/579) owns real Windows runs. [#580](https://github.com/MatthiasBurger-Coder/Tiny-Swarm-World/issues/580) owns the release decision. |
| [Component evidence](evidence/lcm-w09-qualification.md) | Bounded historical transitions | Check [runner applicability](evidence/lcm-w09-transition-proposal.md) before treating a candidate as executable |

A test fixture can verify a dispatch decision. A real login requires the intended browser or API client. A release decision needs the applicable results for one candidate. Retain dated records for provenance and use [the task index](../01-product/classic.md) for current operating instructions.

## Windows 11 and WSL2 RC11

**28 December 2026 · GO for the tested experimental profile only.** [#580](https://github.com/MatthiasBurger-Coder/Tiny-Swarm-World/issues/580) adopts the [independent #579 audit and report hashes](https://github.com/MatthiasBurger-Coder/Tiny-Swarm-World/issues/579#issuecomment-8137727624). The audit returned exit 0 and `qualified=True`. All 30 rows passed, all four summaries matched and the reports recorded zero interventions. Use the [operator quickstart](../03-user-guide/user_guide/windows-preparation.md#quickstart-for-rc11) and [runbook](../04-operations/manuals/wsl2-service-access.md).

| Tested component | Version or scope |
|---|---|
| [RC11 candidate](https://github.com/MatthiasBurger-Coder/Tiny-Swarm-World/releases/tag/beta-1-wsl13-rc11) and [frozen operator guide](https://github.com/MatthiasBurger-Coder/Tiny-Swarm-World/blob/2d61fc2fe489c65f95a70b5241166f3dd2572e8b/documentation/handbook/04-operations/manuals/wsl2-service-access.md) | `2d61fc2fe489c65f95a70b5241166f3dd2572e8b` |
| Upgrade source | `1780746861b9e09ed3abf4717ee63229a1819a15` |
| Registered platform | Windows 11 build 10.0.26200.0, WSL2 NAT, Ubuntu 24.04, Incus 7.8, 19 selected services, linked recovery with service approval |

| Profile and scenario | Management revision | Independent result |
|---|---|---|
| Clean platform | `c6f96a39c64e2b2c4c276b23988817d443e15b42` | PASS 13/13, including cold start, logon, reboot, controlled outage and cleanup |
| Existing platform | `c6f96a39c64e2b2c4c276b23988817d443e15b42` | PASS 13/13, unrelated registration and exported marker retained |
| Existing upgrade | `ea63f7b36093dff05140131dd9a91d506c2136a8` | PASS 2/2, source baseline, upgrade and repeat no-op |
| Existing interrupted upgrade | `7e21db3d3c6aa638a130bd472cf13b4e19c9c2b3` | PASS 2/2, source baseline, supervised restart, authenticated data check and repeat no-op |

**NO-GO for broader support.** Exclude other revisions, host or network combinations, WSL1, unattended startup without owner sign-in and arbitrary upgrades or downgrades. The isolated upgrade pair grants no general wrapper transition. Native Linux remains the reference runtime. Its 0.6.3 evidence above stays unchanged and [#550](https://github.com/MatthiasBurger-Coder/Tiny-Swarm-World/issues/550) remains a separate readiness decision.

**Remaining uncertainties.** Historical source preparation required recovery after deployment apply. The original cause remains unknown. A later API request exhausted GitHub quota, but the first preview's HTTP status is unknown. R65c failed API/data verification. A fresh login returned the expected bytes and the old token's rejection reason remains unproven. Only the interrupted upgrade needed the revised authentication observer. Preserve failed reports separately.

**Reproduction and retest.** Follow the [campaign contract](https://github.com/MatthiasBurger-Coder/Tiny-Swarm-World/blob/2d61fc2fe489c65f95a70b5241166f3dd2572e8b/modules/tsw_windows_wsl/ACCEPTANCE.md) on an authorized registered host. Use a fresh deployment per row above, retain state within each run and [inspect each upgrade source](../04-operations/manuals/wsl2-service-access.md#wsl-10-live-acceptance-and-handoff). In the interactive owner session run `./modules/tsw_windows_wsl/resume_acceptance.ps1 -Plan $plan -Approval $approval` with that run's reviewed plan and digest. Record sign-ins, source preparation and the planned one-time restart separately.

With the four signed reports in table order, run `python.exe -B -m modules.tsw_windows_wsl.acceptance --audit $clean $existing $upgrade $recovery`. Compare summaries and hashes with the independent record. Keep originals private. Repeat all four runs for a changed candidate or frozen guide. For controller-only changes document impact and repeat affected runs. Withhold approval on missing observations, manual repair or a failed audit. This documentation update did not repeat live runs or independently revalidate private signatures.
