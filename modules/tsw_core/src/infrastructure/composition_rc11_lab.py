"""Private RC11 test controller. No unattended authorization or persisted credentials."""
from contextlib import contextmanager
import os
from pathlib import Path
import sys

from tiny_swarm_world.infrastructure.process.runner import ProcessRunnerError, SubprocessProcessRunner
from tiny_swarm_world.domain.configuration.internal_test_credentials import internal_test_credentials
from tiny_swarm_world.infrastructure.adapters.installation.credentials import _normalize_infisical_login_email


_KEYS = tuple("TSW_" + suffix for suffix in (
    "PORTAINER_ADMIN_PASSWORD", "NEXUS_ADMIN_PASSWORD", "JENKINS_ADMIN_PASSWORD",
    "PULSAR_TOKEN_SECRET_KEY", "PULSAR_ADMIN_TOKEN", "PULSAR_MANAGER_ADMIN_PASSWORD",
    "SONARQUBE_ADMIN_PASSWORD", "POSTGRES_PASSWORD", "INFISICAL_LOGIN_EMAIL",
    "INFISICAL_BOOTSTRAP_ADMIN_PASSWORD", "INFISICAL_ENCRYPTION_KEY",
    "INFISICAL_AUTH_SECRET", "INFISICAL_POSTGRES_PASSWORD",
    "INFISICAL_REDIS_PASSWORD", "SONARQUBE_POSTGRES_PASSWORD",
))


def _check_context(runner):
    import pwd

    if not (os.environ.get("WSL_DISTRO_NAME") == "TSW-Ubuntu"
            and pwd.getpwuid(os.geteuid()).pw_name == "tswoperator"
            and str(Path.cwd()) == "/home/tswoperator/management-92338b17"
            and os.environ.get("TSW_REPOSITORY_ROOT") in ("/home/tswoperator/tsw-source", "/home/tswoperator/tsw-recovery")
            and os.environ.get("TSW_WSL_SESSION_PEER") == "1"
            and sys.stdin.isatty() and sys.stderr.isatty()
            and runner.run_text(["/usr/bin/git", "rev-parse", "HEAD"], check=True).stdout.strip()
            == os.environ.get("TSW_WSL_MANAGEMENT_REVISION")):
        raise ValueError("Unexpected RC11 management context")


@contextmanager
def _runtime():
    runner = SubprocessProcessRunner(default_timeout_seconds=60)
    _check_context(runner)
    catalog = internal_test_credentials()
    values = {key: catalog.get(key) for key in _KEYS}
    if not all(values.values()):
        raise ValueError("Missing test configuration")
    _normalize_infisical_login_email(values)
    previous = {key: os.environ.get(key) for key in _KEYS}
    if any(value is not None and value != values[key] for key, value in previous.items()):
        raise ValueError("Conflicting operator configuration")
    sudo = "/usr/bin/sudo"
    cached = runner.run_text([sudo, "-n", "-v"]).returncode == 0
    if not cached and runner.run_text([sudo, "-v"], capture_output=False).returncode:
        raise ValueError("Operator validation failed")
    try:
        if runner.run_text([sudo, "-n", "--", "/usr/bin/ss", "-H", "-O", "-ltnp"]).returncode:
            raise ValueError("Listener observation failed")
        os.environ.update(values)
        yield
    finally:
        for key, value in previous.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value
        if not cached and runner.run_text([sudo, "-k"]).returncode:
            raise ValueError("Ticket cleanup failed")


@contextmanager
def confirmed_runtime():
    try:
        with _runtime():
            yield
    except ProcessRunnerError:
        raise ValueError("RC11 runtime validation failed") from None
