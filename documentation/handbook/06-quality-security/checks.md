# Quality and security | What each check establishes

[Security manual](manuals/security-manual.md) · [Quality policy](qms/qms-light.md) · [Verification states](../05-development/process/verification-state-policy.md)


```mermaid
flowchart TD
  A["Proposed action"] --> B{"Inspection only?"}
  B -->|Yes| C["Read the selected target and report limits"]
  B -->|No| D{"Identity and ownership verified?"}
  D -->|No| E["Stop before mutation"]
  D -->|Yes| F["Preview effects and recovery"]
  F --> G{"Required consent present?"}
  G -->|No| E
  G -->|Yes| H["Apply only the reviewed action"]
  H --> I["Verify actual result and redact evidence"]
```

| Boundary | Check | If it fails |
|---|---|---|
| Identity | Distribution, owner, checkout and recorded installation agree | Re-select the original target. Do not silently use the default WSL distribution. |
| Exposure | Only intended addresses, ports and hostnames belong to this installation | Identify the listener owner before changing any firewall or forwarding rule. |
| TLS | Client trusts the intended issuer and hostname | Verify the public CA fingerprint and client trust store. A request that skips TLS verification is diagnostic only. |
| Credentials | The selected source is protected and the account works | Follow [credential precedence](../02-architecture/arc42/08_configuration/credential-source-precedence.md). Do not publish secret values. |
| Recovery | A compatible recovery record or tested backup exists for the intended action | Preserve existing data. Identify what can be recovered before proceeding. |
| Evidence | Results include the revision, environment and observed outcome | Separate unavailable checks from failed and passed checks. |

Keep private state on the installation host. In a report include the phase, exit code and sanitized symptom. Remove tokens, passwords, private keys, session cookies and raw environment contents. Use the [audit register](audit/README.md) for tracked findings.
