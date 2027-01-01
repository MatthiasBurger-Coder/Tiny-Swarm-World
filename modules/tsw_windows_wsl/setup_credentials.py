"""Process-scoped inputs for the WSL setup and recovery CLI."""
from contextlib import contextmanager
import getpass
import os
from pathlib import Path
import shlex
import stat
import tempfile
import warnings

from . import workspace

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
from tiny_swarm_world.infrastructure.composition_operator_configuration import load_operator_configuration


def prepare_guided_credentials() -> None:
    """Create missing first-use inputs only. Never replace recovery credentials."""
    path = Path.cwd() / ".tiny-swarm-world/local/live-installation.env"
    workspace.directory(path.parent.parent, private=True)
    if os.path.lexists(path.parent):
        workspace.directory(path.parent, private=True)
    if not os.path.lexists(path):
        if input(f"Save private Infisical inputs at {path} (0600)? Type yes: ") != "yes":
            raise SystemExit(130)
        values = {}
        with warnings.catch_warnings():
            warnings.simplefilter("error", getpass.GetPassWarning)
            for name in ("LOGIN_EMAIL", "BOOTSTRAP_ADMIN_PASSWORD", "ENCRYPTION_KEY",
                         "AUTH_SECRET", "POSTGRES_PASSWORD", "REDIS_PASSWORD"):
                try:
                    value = getpass.getpass(f"Infisical {name} (hidden): ")
                except getpass.GetPassWarning:
                    raise SystemExit("Use an interactive terminal with hidden input.") from None
                if not value.strip() or not value.isprintable():
                    raise SystemExit("Enter a nonempty single-line value.")
                values[f"TSW_INFISICAL_{name}"] = value
        path.parent.mkdir(mode=0o700, exist_ok=True)
        workspace.directory(path.parent, private=True)
        with tempfile.NamedTemporaryFile(mode="w", dir=path.parent, encoding="utf-8") as file:
            for key, value in values.items():
                file.write(f"{key}={shlex.quote(value)}\n")
            file.flush()
            if load_operator_configuration(Path(file.name)) != values:
                raise SystemExit("Unsupported operator input format.")
            os.link(file.name, path)
    info = path.lstat()
    workspace.require(stat.S_ISREG(info.st_mode) and info.st_uid == os.geteuid()
                      and stat.S_IMODE(info.st_mode) == 0o600 and info.st_nlink == 1,
                      "Check private operator configuration ownership and permissions")
    installer_exports()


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
