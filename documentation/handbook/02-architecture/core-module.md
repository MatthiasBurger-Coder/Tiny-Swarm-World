# Physical modules

[Host and code diagrams](classic-runtime.md) · [Package metadata](../../../pyproject.toml)

| Module | Owns | Entry point |
|---|---|---|
| [Core](../../../modules/tsw_core) | Domain, application ports, runtime adapters, service assets and shared tests | Python package `tiny_swarm_world` from `modules/tsw_core/src` |
| [Native Linux](../../../modules/tsw_native_linux) | Host preparation, guided setup and compatibility launchers | `setup_linux.sh`, `install.sh`, `./tsw` |
| [Windows and WSL2](../../../modules/tsw_windows_wsl) | Windows readiness, guest provisioning, workspace transfer, session and access checks | `setup_wsl.ps1` with one explicit mode |

The deployment root owns packaging and lock-file contracts, local state and
credential/environment anchors. `tsw_core.discover_root()` returns that root;
the core descriptor resolves physical source/configuration paths beneath it.
Explicit infrastructure overrides retain their semantics. Lifecycle adapters
recognize historical release layouts and reject incomplete module deployments.

Public `./install.sh` and `./tsw` are thin forwarders to the Linux module,
which invokes core. Flags, quoting, stdin, environment and status propagate
through the forwarding entry points.

The Windows module stages the reviewed bridge binding. Core checks that binding for the selected guest. Native Linux does not depend on Windows forwarding.

When verification is authorized, module ownership and native forwarding are
covered by `modules.tsw_core.tests.architecture.test_core_module`,
`modules.tsw_core.tests.architecture.test_edition_modules` and
`modules.tsw_core.tests.infrastructure.adapters.lifecycle.test_product_layout`.
Follow `AGENTS.md` for the required remote test target.
