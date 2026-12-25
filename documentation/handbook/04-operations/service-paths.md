# Service access | What runs where?

[Operator manual](manuals/operator-manual.md) · [Login instructions](../03-user-guide/user_guide/usage.adoc#infisical-credentials) · [Troubleshooting](../03-user-guide/user_guide/troubleshooting.adoc#first-response)

## Browser route


```mermaid
flowchart TD
  A["Browser opens a service hostname"] --> B{"Client location"}
  B -->|Native host| C["Local HTTPS listener"]
  B -->|Windows| D["Windows loopback and portproxy"]
  D --> E["WSL2 redirect and relay"]
  E --> F["Guest loopback listener"]
  C --> G["Incus manager ingress"]
  F --> G
  G --> T["Traefik selects route and terminates TLS"]
  T --> S["Selected service"]
  S --> U["Application checks user access"]
```

Use this path for the service-access profile and the documented WSL NAT bridge. Opening a direct service URL does not require the dashboard to proxy that request. If guest HTTPS works but the Windows browser fails, compare the current guest address, the Windows forwarding target and the client trust store. [Trace the individual ports](manuals/wsl2-service-access.md#3-locate-the-failed-hop).

## Which service do I open?

These are preferred local names for the full profile. Verify the actual selection and overrides first. The dashboard can contain links to services that are not ready.

| Host under `.tsw.local` | Purpose | Useful check after signing in |
|---|---|---|
| `service-access` | Landing page with links and credential references | Open a selected application from the table |
| `portainer` | Inspect Swarm stacks, tasks and deployment state | Compare a service's desired and running replicas |
| `nexus` | Store artifacts and provide registry proxies | Locate the expected repository and an artifact |
| `jenkins` | Run build pipelines | Inspect the last build and its result |
| `sonarqube` | Review static analysis | Read a project's latest analysis and quality gate |
| `swagger` | Browse the managed API documentation | Load a known API definition |
| `pulsar` | Open Pulsar Manager | Inspect the intended messaging environment |
| `pulsar-api` | Call the Pulsar admin API | Request `/admin/v2/clusters` using an authorized bearer token |
| `infisical` | Manage secrets and synchronized references | Check the intended project and access rights |

Start at **https://service-access.tsw.local**. Traefik owns ingress on 80/443 in this profile. Incus manages the node containers. Docker Swarm schedules tasks. These infrastructure roles do not require a separate dashboard login for every request.

## Example workflow


```mermaid
flowchart TD
  A["Developer submits a build"] --> B["Jenkins pipeline"]
  B -->|Fetch dependencies| C["Nexus"]
  B -->|Send analysis| D["SonarQube"]
  B -->|Publish artifact| C
  E["Operator checks the deployment"] --> F["Portainer"]
  F --> G["Swarm tasks"]
  H["Developer opens API documentation"] --> I["Swagger"]
```

This is an example of how a team can combine the services. Configure the pipeline, integrations and permissions separately. Installing the applications does not create this pipeline or deploy a project.

## How to find the bootstrap account


```mermaid
flowchart TD
  A["Choose service and installation"] --> B{"Explicit credentials supplied?"}
  B -->|Yes| C["Consult the protected source used for that run"]
  B -->|No| D["Consult the internal test catalog"]
  C --> E["Verify the actual account"]
  D --> E
  E --> F{"Item synchronization confirmed?"}
  F -->|Yes| G["Check authorized Infisical project"]
  F -->|No| H["Use the original source or documented recovery"]
```

After bootstrap an applicable secure provider value takes precedence for consumers that use it. See [the resolver by phase](../02-architecture/arc42/08_configuration/credential-source-precedence.md#bootstrap-sequence).

Use the installation report to locate the effective protected file. The native default is `.tiny-swarm-world/local/live-installation.env` under the checkout. For a staged guest use the private Linux checkout. A separate legacy Windows-mounted checkout needs an explicit protected file on Linux storage outside that checkout. Portainer uses `admin`. Infisical uses its configured email. Check the [service-specific catalog](../02-architecture/arc42/08_configuration/internal-test-credential-catalog.md) for exceptions. A changed input does not automatically rotate a running account. Never paste passwords, private keys or tokens into evidence.
