"""Process-scoped inputs for the WSL setup and recovery CLI."""
from contextlib import contextmanager
import os
from pathlib import Path

from tiny_swarm_world.application.services.credential_resolution import CREDENTIAL_SOURCE_MAP_ENVIRONMENT
from tiny_swarm_world.domain.configuration.configuration_contract import (
    default_configuration_contract,
    missing_traefik_secret_name_defaults,
)
from tiny_swarm_world.domain.deployment import ServiceStackProfile, service_stack_contracts_for_profile
from tiny_swarm_world.infrastructure.adapters.installation.bootstrap_configuration import SimpleInstallerError
from tiny_swarm_world.infrastructure.adapters.repositories.installer_configuration_repository import (
    InstallerConfigurationRepository,
)
from tiny_swarm_world.infrastructure.composition_installation import prepare_bootstrap_environment


def installer_exports() -> dict[str, str]:
    """Resolve the Linux installer's inputs without importing shell or host controls."""
    try:
        inputs = prepare_bootstrap_environment(os.environ, Path.cwd())
        allowed = {item.key for item in default_configuration_contract().requirements}
        allowed.add(CREDENTIAL_SOURCE_MAP_ENVIRONMENT)
        exports = {k: inputs[k] for k in allowed if k in inputs and inputs[k] != os.environ.get(k)}
        exports.update(missing_traefik_secret_name_defaults(inputs, empty_is_missing=True))
        contracts = service_stack_contracts_for_profile(ServiceStackProfile.SERVICE_ACCESS)
        InstallerConfigurationRepository.validate_environment(
            {**os.environ, **exports}, stack_names=tuple(item.stack_name for item in contracts),
            include_setup=True,
        )
        return exports
    except (OSError, ValueError, SimpleInstallerError):
        raise SystemExit("Invalid WSL installer configuration.") from None


@contextmanager
def setup_credentials():
    exports = installer_exports()
    previous = {key: os.environ.get(key) for key in exports}
    try:
        os.environ.update(exports)
        yield
    finally:
        for key, value in previous.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value
