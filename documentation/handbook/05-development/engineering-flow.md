# Engineering | From a requirement to a verified change

[Operator procedures](../01-product/classic.md) · [Developer Manual](manuals/developer-manual.md) · [Shared capabilities](process/shared-capabilities.md)

This route is for contributors. Running Classic locally does not require the engineering workflow.


```mermaid
flowchart TD
  A["Read the issue and inspect existing behavior"] --> B["Record requirement IDs and observable scenarios"]
  B --> C["Classify affected modules and hosts"]
  C --> D{"Cross-platform or high risk?"}
  D -->|Yes| E["Five Amigos review with key user"]
  D -->|No| F["Applicable local review"]
  E --> G["Implement a scoped change"]
  F --> G
  G --> H["Run applicable checks and map evidence"]
  H --> I{"Required result missing?"}
  I -->|Yes| J["Record gap, cause and next owner"]
  I -->|No| K["Independent completion audit"]
```

## How the handoffs work

| Decision | Responsible source | Output |
|---|---|---|
| What must change? | [Issue discipline](process/issue-completion-discipline.md) | Stable requirement IDs, scope, reuse and observable outcomes |
| Which code owns the change? | [Modules](../02-architecture/core-module.md) and [call flow](../02-architecture/classic-runtime.md) | A change to the shared use case or the specific platform adapter |
| Who reviews it? | [Review selection](https://github.com/MatthiasBurger-Coder/Tiny-Swarm-World/issues/604) | Requirement, architecture, development and test perspectives, plus the key user for applicable decisions |
| How is it checked? | [Verification policy](process/verification-state-policy.md) | Separate native Linux, Windows PowerShell and named WSL guest observations where applicable |
| Can it be closed? | [Evidence interpretation](../07-evidence-release/results.md) | A reviewer can trace every required outcome to the matching revision and environment |

Example: a PowerShell mode-selection change needs Windows input and exit-code tests. If the handoff changes, cover the named guest. A shared installer change also affects the native path. Use the existing [workflow authoring](process/workflow-create.md) and [execution](process/workflow-execute.md) procedures. On failure identify the cause and missing prerequisite before retrying. Keep unresolved live or external checks visible.
