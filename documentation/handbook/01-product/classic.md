# Classic | Start with the task

Classic runs a local Docker Swarm inside Incus containers. Native Ubuntu is the reference host. Windows 11 uses a dedicated Ubuntu distribution under WSL2. “Guest” means that distribution. The Swarm nodes are containers inside it.

## Which path fits?


```mermaid
flowchart TD
  A["What do you need?"] --> B{"Already installed?"}
  B -->|No| C{"Host"}
  C -->|Ubuntu| L["Guided Linux setup"]
  C -->|Windows 11| W["Staged WSL2 setup"]
  B -->|Yes| D{"Goal"}
  D -->|Open a service| E["Check route and login"]
  D -->|Change versions| F["Check upgrade eligibility"]
  D -->|Recover| G["Locate the failed phase"]
```

| Goal | Start here | What you should see |
|---|---|---|
| Install on native Ubuntu | [Linux setup](../03-user-guide/installation-flow.md#native-ubuntu) | A preview, approval prompts and a completion report |
| Install on Windows | [WSL2 stages](../03-user-guide/user_guide/windows-preparation.md) | Host readiness, a named distribution and an explicit Linux handoff |
| Open an application | [Service directory](../04-operations/service-paths.md) | A working route followed by a separate sign-in check |
| Inspect or change the installation | [Command map](../03-user-guide/commands.md) | Which operation reads, writes or removes state |
| Add a service or update a version | [Change decision](../03-user-guide/changes.md) | A preview or the reason the target is unavailable |
| Resume after a failure | [Recovery decisions](../04-operations/recovery.md) | The last completed phase and the next safe action |
| Understand the implementation | [Architecture and code](../02-architecture/classic-runtime.md) | Which module handles each request and where state lives |

## What is available today?

Use `./setup_linux.sh` on native Ubuntu. In PowerShell, start with `.\setup_wsl.ps1 -Preflight`. Without a mode the Windows wrapper returns exit 2. In a prepared Linux shell the installed command is `tiny-swarm-world`. The repository's `./tsw` is a forwarding script for that same command vocabulary.

| Proposed change | Current boundary |
|---|---|
| [#647 · Simple Installation](https://github.com/MatthiasBurger-Coder/Tiny-Swarm-World/issues/647) | Windows still requires explicit stages. The Linux installer already guides the operator. |
| [#648 · Simple Updates](https://github.com/MatthiasBurger-Coder/Tiny-Swarm-World/issues/648) | Use [on-demand updates](../03-user-guide/commands.md#on-demand-updates) to inspect Classic or select installed applications. Preview is the default. Applying a change requires an eligible transition and live approval. |
| [#649 · Simple Operations](https://github.com/MatthiasBurger-Coder/Tiny-Swarm-World/issues/649) | Unified status, start, stop, restart, backup, restore, repair and uninstall shortcuts are proposed. Never substitute reset for stop. |

For a local test system, use the existing Classic runtime. Ansible, Terraform, Kubernetes, additional physical hosts and an engineering test runner are outside this installation path.

## Diagram directory

Follow a question to its diagram. Each view explains which component owns the action and what to inspect next.

| Question | Diagrams and procedures |
|---|---|
| Where do I start? | [Choose a task](#which-path-fits) · [Host preparation](contracts/bootstrap.md) · [Windows checks](../03-user-guide/user_guide/windows-preparation.md#1-check-windows) · [Linux setup](../03-user-guide/installation-flow.md#native-ubuntu) · [Completion](../03-user-guide/installation-flow.md#when-is-setup-finished) |
| What calls what? | [Host boundary](../02-architecture/classic-runtime.md#host-boundary) · [Code boundaries](../02-architecture/classic-runtime.md#code-boundaries) · [Package dependencies](../02-architecture/arc42/05_analysis/arch-03-21-resulting-architecture.md#package-responsibilities-and-dependency-direction) · [Node topology](../02-architecture/classic-runtime.md#deployment-topology) · [Installation sequence](../02-architecture/classic-runtime.md#installation-sequence) |
| How do I change an installation? | [Command choice](../03-user-guide/commands.md#decide-before-changing-anything) · [Update type](../03-user-guide/changes.md#read-the-installed-state-first) · [Application selection](../03-user-guide/changes.md#select-applications) |
| How do services work together? | [HTTPS route](../04-operations/service-paths.md#browser-route) · [Windows ports](../04-operations/manuals/wsl2-service-access.md#3-locate-the-failed-hop) · [Build example](../04-operations/service-paths.md#example-workflow) |
| Where do credentials come from? | [Find the account](../04-operations/service-paths.md#how-to-find-the-bootstrap-account) · [Infisical bootstrap](../02-architecture/arc42/08_configuration/credential-source-precedence.md#bootstrap-sequence) |
| Where did it fail? | [Recovery choice](../04-operations/recovery.md) · [Dashboard diagnosis](../04-operations/recovery.md#when-the-dashboard-is-unavailable) |
| How is a change verified? | [Engineering flow](../05-development/engineering-flow.md) · [Approval and security](../06-quality-security/checks.md) · [Release evidence](../07-evidence-release/results.md) |
