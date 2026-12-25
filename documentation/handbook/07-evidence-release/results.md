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
