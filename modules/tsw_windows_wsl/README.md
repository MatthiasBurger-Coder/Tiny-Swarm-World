# Tiny-Swarm-World-WSL

Experimental operator tools for a dedicated Ubuntu WSL2 NAT distribution.

## Status

Start with the [installation and restart checklist](../../documentation/handbook/04-operations/manuals/wsl2-service-access.md).
The full Windows installer and bridge remain external to these helpers.
The original Tiny-Swarm-World-WSL commit
`c794e7fa335da0a54622efb270b4762bd0aa9039` contained only a README.
For the current manual prerequisites and limits, see the
[WSL2 installation guide](../../documentation/handbook/03-user-guide/user_guide/installation.adoc#wsl2-installation).

## Run order

| Where | Command or script | Boundary |
|---|---|---|
| Guest before preparation | [wsl_access.py](wsl_access.py) with `--prepare-binding` | Preview the pinned archive, then stage it with `--apply` |
| Windows owner after bridge preparation | [windows_session.ps1](windows_session.ps1) with `-Distro` | Inspect, hold a foreground session, or opt into a per-user logon task |
| Guest deployment | [Experimental host verification](#experimental-host-verification) | Use the same reviewed checkout and protected environment |
| Guest after deployment | [wsl_access.py](wsl_access.py) with `--ca-sha256` | Check ownership, provision the two units and optionally initialize the dedicated test CRL |
| Windows owner | [windows_access.ps1](windows_access.ps1) | Verify both SHA-256 values, install missing approved trust with `-Apply`, check HTTPS |

Use the [guest commands](../../documentation/handbook/04-operations/manuals/wsl2-service-access.md#4-guest-forwarding)
and [Windows commands](../../documentation/handbook/04-operations/manuals/wsl2-service-access.md#5-trust-and-revocation)
in order. Both tools default to inspection. The guest export is public
material only. No native Linux entry point calls these scripts.

## Verification

From the repository root in the selected Linux guest, use the system
Python with Ubuntu's cryptography package for the access tests. Use
the project environment for the experimental entry tests.

```bash
/usr/bin/python3 -B -m unittest modules.tsw_windows_wsl.tests.test_wsl_access
.tiny-swarm-world/install-venv/bin/python -B -m unittest modules.tsw_windows_wsl.tests.test_experimental modules.tsw_windows_wsl.tests.test_entry
```

Check for skipped tests when the cryptography dependency is missing.
These tests do not install services or change Windows trust. Use the
checklist for live verification.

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

[Manual WSL2 baseline and retest procedure](WSL-01.md) records the deferred
decision and the shared Incus bridge conflict.

## Experimental host verification

The [scoped decision](../../documentation/handbook/02-architecture/arc42/09_decisions/adr-wsl-experimental-host.adoc)
allows an explicit Linux-side experiment for the prepared WSL2 service-access
fixture. Standard Classic setup retains its native-only binding.

Use the reviewed external manifest and scripts from the WSL-01 ledger,
the Classic port registry, an explicit distro and loopback addresses.
Keep the protected Windows service running. Use a clean candidate checkout,
its own editable Python environment, the staged preparation and preflight,
an authenticated terminal and the protected setup environment. From the
repository root, only with approval to create nodes and deploy services, run

```sh
PYTHONPATH=. python -m modules.tsw_windows_wsl --check
PYTHONPATH=. python -m modules.tsw_windows_wsl --live --approve-live
```

The module checks the WSL2 adapter and Windows bridge before setup or
recovery can create or resume an intent. `--check` runs only this read-only
verification. The live command repeats it automatically. Use this entry
instead of calling the native setup command inside WSL2.

Append `--recover` only for an existing operation on that same revision and
configuration. Never transfer an intent between revisions. Both host phases
inspect the bridge without refreshing or removing it. If blocked, check
the target, ownership, installed bundle, mappings and heartbeat before retrying.
Host verification makes no claim about application availability or logins.

The experimental command supplies the installer's default Docker secret
names for missing or empty Traefik certificate, key and dashboard references.
It preserves explicit names and restores the caller's environment on exit.
These are references to existing Docker secrets. No key material is exported
by this step.

For Windows acceptance, check the guest address targeted by portproxy after
the application has started. A loopback-only Incus listener needs a separate
forwarder. A `socat_missing_skipped` result leaves Windows access unverified.
The [first N26 experiment](WSL-01.md#n26-recovery-and-forwarding) used a
temporary 443 listener that blocked recovery. The later
[gateway-only relay](WSL-01.md#n26-https-and-distribution-restart--2026-12-20-utc)
keeps Incus alone on loopback 443. Do not layer the two solutions.
