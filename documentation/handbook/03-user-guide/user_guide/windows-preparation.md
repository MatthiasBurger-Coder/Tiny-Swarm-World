# Windows preparation and external bridge

The former Windows setup entry point and bridge bundle were removed.
For the scoped test environment, use the [WSL2 operator checklist](../../04-operations/manuals/wsl2-service-access.md).
The Windows module can stage the reviewed external binding, install guest
units and verify Windows HTTPS. Windows feature activation and distribution
provisioning remain operator prerequisites.

Use the [Linux installation instructions](installation.adoc) from a prepared
Linux environment. This does not provide Windows feature activation, WSL
lifecycle management, Windows certificate trust or Windows browser forwarding.
Existing WSL runtime adapters still require any applicable external-host bindings;
missing prerequisites remain blockers.

Earlier Windows preparation instructions and qualification results are historical
and remain available in Git and the [evidence catalogue](../../07-evidence-release/README.adoc).
They do not qualify this checkout or restore the removed tools.
