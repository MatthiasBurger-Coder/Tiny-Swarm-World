# Tiny-Swarm-World-WSL

Windows bootstrap for Tiny Swarm World. Prepare a dedicated WSL2 Ubuntu environment and delegate installation to the native Linux installer.

## Status

This module contains the original project brief. The PowerShell entry point and
Windows bridge are planned. No executable installer was present in the
[source revision](https://github.com/MatthiasBurger-Coder/Tiny-Swarm-World-WSL/commit/c794e7fa335da0a54622efb270b4762bd0aa9039).
For the current manual prerequisites and limits, see the
[WSL2 installation guide](../../documentation/handbook/03-user-guide/user_guide/installation.adoc#wsl2-installation).

## Module boundaries

Use one checkout and record one Git revision for each integration run.

- Keep Windows preflight, distribution provisioning, bridge assets and their tests here.
- Use the public Linux entry points from the same checkout. Keep native preparation
  in [tsw_native_linux](../tsw_native_linux/) and shared lifecycle logic in
  [tsw_core](../tsw_core/). Native installation must work without Windows tooling.
- Keep generated bindings, credentials and machine-specific state out of Git.

Start with [WSL-01](https://github.com/MatthiasBurger-Coder/Tiny-Swarm-World/issues/566)
under the [Windows EPIC](https://github.com/MatthiasBurger-Coder/Tiny-Swarm-World/issues/565).
The [Ansible experiment](https://github.com/MatthiasBurger-Coder/Tiny-Swarm-World/issues/554)
has a separate adoption decision.
