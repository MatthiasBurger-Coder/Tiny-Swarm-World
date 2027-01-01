"""Public composition facade for Tiny Swarm World.

The concrete infrastructure wiring lives in focused internal composition
modules. This facade deliberately keeps the established import path stable for
the CLI, integrations, and compatibility tests while avoiding configuration,
probing, and runtime-construction details here.
"""

from __future__ import annotations

import importlib
import sys
from types import FunctionType
from typing import Any
from pathlib import Path

from . import composition_runtime as _runtime


def build_native_preparation_service(
    repository_root: Path, *, service_profile: str = "service-access"
) -> Any:
    """Wire the independent native host preparation boundary."""
    from .composition_native_preparation import build_native_preparation_service as build

    return build(repository_root, service_profile=service_profile)


_RUNTIME_BUILDER_NAMES = (
    "build_application_logger",
    "build_host_environment_detector",
    "build_host_detection_service",
    "build_host_preparation_service",
    "build_project_filesystem_inspector",
    "build_preflight_service",
    "build_configuration_validation_service",
    "build_compose_file_repository",
    "build_network_doctor_service",
    "build_read_only_hang_diagnostics",
    "build_preflight_evidence_writer",
    "build_process_runner",
    "build_network_repair_service",
    "build_network_repair_options",
    "build_post_install_preflight_service",
    "build_setup_ui",
    "run_setup_with_terminal_status",
    "build_platform_services",
    "build_artifact_services_for_provider",
    "build_lxc_artifact_services",
    "build_deployment_services_for_provider",
    "build_lxc_deployment_services",
    "build_setup_services",
    "build_classic_update_workflow",
    "build_application_services",
)

_BOUNDARY_MODULES = {
    "build_network_doctor_service": "composition_network",
    "build_network_repair_service": "composition_network",
    "build_network_repair_options": "composition_network",
    "build_host_preparation_service": "composition_platform",
    "build_platform_services": "composition_platform",
    "build_artifact_services_for_provider": "composition_artifacts",
    "build_lxc_artifact_services": "composition_artifacts",
    "build_deployment_services_for_provider": "composition_deployment",
    "build_lxc_deployment_services": "composition_deployment",
    "build_setup_services": "composition_setup",
    "build_classic_update_workflow": "composition_setup",
    "build_application_services": "composition_setup",
    "run_setup_with_terminal_status": "composition_setup",
}


def _delegate(name: str, *args: Any, **kwargs: Any) -> Any:
    _sync_compatibility_overrides()
    module_name = _BOUNDARY_MODULES.get(name)
    if module_name is None:
        return getattr(_runtime, name)(*args, **kwargs)
    module = importlib.import_module(f".{module_name}", __package__)
    return getattr(module, name)(*args, **kwargs)


def _sync_compatibility_overrides() -> None:
    """Make legacy facade patch points visible to the internal runtime module.

    Existing tests and integrations patch selected composition symbols. The
    facade remains the supported patch/import surface, so an explicitly
    replaced facade attribute is copied to the runtime module immediately
    before a delegated builder runs. Unmodified builder wrappers restore the
    original runtime callable and never create a recursive alias.
    """

    _sync_runtime_overrides()
    _refresh_loaded_boundary_modules()


def _sync_runtime_overrides() -> None:
    for name, original in _RUNTIME_ORIGINALS.items():
        facade_value = globals().get(name, original)
        if facade_value is _FACADE_DEFAULTS[name]:
            setattr(_runtime, name, original)
        else:
            setattr(_runtime, name, facade_value)

    for name, original in _RUNTIME_DEFAULTS.items():
        if name in _RUNTIME_BUILDER_NAMES:
            continue
        setattr(_runtime, name, globals().get(name, original))


def _refresh_loaded_boundary_modules() -> None:
    for module_name in set(_BOUNDARY_MODULES.values()):
        module = sys.modules.get(f"{__package__}.{module_name}")
        if module is None:
            continue
        refresh = getattr(module, "_refresh_runtime_symbols", None)
        if refresh is not None:
            refresh()
        _sync_boundary_overrides(module)


def _sync_boundary_overrides(module: Any) -> None:
    boundary_defaults = getattr(module, "_BOUNDARY_DEFAULTS", {})
    for name, default in boundary_defaults.items():
        facade_value = globals().get(name)
        if facade_value is _FACADE_DEFAULTS.get(name, default):
            setattr(module, name, default)
        else:
            setattr(module, name, facade_value)


def __getattr__(name: str) -> Any:
    """Expose established runtime symbols without copying implementation here."""

    value = getattr(_runtime, name)
    if isinstance(value, FunctionType):
        def delegated(*args: Any, **kwargs: Any) -> Any:
            return _delegate(name, *args, **kwargs)

        delegated.__name__ = value.__name__
        delegated.__doc__ = value.__doc__
        return delegated
    return value


def __dir__() -> list[str]:
    return sorted(set(globals()) | set(dir(_runtime)))


def build_application_logger(*args: Any, **kwargs: Any) -> Any:
    return _delegate("build_application_logger", *args, **kwargs)


def build_host_environment_detector(*args: Any, **kwargs: Any) -> Any:
    return _delegate("build_host_environment_detector", *args, **kwargs)


def build_host_detection_service(*args: Any, **kwargs: Any) -> Any:
    return _delegate("build_host_detection_service", *args, **kwargs)


def build_host_preparation_service(*args: Any, **kwargs: Any) -> Any:
    return _delegate("build_host_preparation_service", *args, **kwargs)


def build_project_filesystem_inspector(*args: Any, **kwargs: Any) -> Any:
    return _delegate("build_project_filesystem_inspector", *args, **kwargs)


def build_preflight_service(*args: Any, **kwargs: Any) -> Any:
    return _delegate("build_preflight_service", *args, **kwargs)


def build_configuration_validation_service(*args: Any, **kwargs: Any) -> Any:
    return _delegate("build_configuration_validation_service", *args, **kwargs)


def build_compose_file_repository(*args: Any, **kwargs: Any) -> Any:
    return _delegate("build_compose_file_repository", *args, **kwargs)


def build_network_doctor_service(*args: Any, **kwargs: Any) -> Any:
    return _delegate("build_network_doctor_service", *args, **kwargs)


def build_read_only_hang_diagnostics(*args: Any, **kwargs: Any) -> Any:
    return _delegate("build_read_only_hang_diagnostics", *args, **kwargs)


def build_preflight_evidence_writer(*args: Any, **kwargs: Any) -> Any:
    return _delegate("build_preflight_evidence_writer", *args, **kwargs)


def build_process_runner(*args: Any, **kwargs: Any) -> Any:
    return _delegate("build_process_runner", *args, **kwargs)


def build_network_repair_service(*args: Any, **kwargs: Any) -> Any:
    return _delegate("build_network_repair_service", *args, **kwargs)


def build_network_repair_options(*args: Any, **kwargs: Any) -> Any:
    return _delegate("build_network_repair_options", *args, **kwargs)


def build_post_install_preflight_service(*args: Any, **kwargs: Any) -> Any:
    return _delegate("build_post_install_preflight_service", *args, **kwargs)


def build_setup_ui(*args: Any, **kwargs: Any) -> Any:
    return _delegate("build_setup_ui", *args, **kwargs)


async def run_setup_with_terminal_status(*args: Any, **kwargs: Any) -> Any:
    return await _delegate("run_setup_with_terminal_status", *args, **kwargs)


def build_platform_services(*args: Any, **kwargs: Any) -> Any:
    return _delegate("build_platform_services", *args, **kwargs)


def build_artifact_services_for_provider(*args: Any, **kwargs: Any) -> Any:
    return _delegate("build_artifact_services_for_provider", *args, **kwargs)


def build_lxc_artifact_services(*args: Any, **kwargs: Any) -> Any:
    return _delegate("build_lxc_artifact_services", *args, **kwargs)


def build_deployment_services_for_provider(*args: Any, **kwargs: Any) -> Any:
    return _delegate("build_deployment_services_for_provider", *args, **kwargs)


def build_lxc_deployment_services(*args: Any, **kwargs: Any) -> Any:
    return _delegate("build_lxc_deployment_services", *args, **kwargs)


def build_setup_services(*args: Any, **kwargs: Any) -> Any:
    return _delegate("build_setup_services", *args, **kwargs)


def build_classic_update_workflow(*args: Any, **kwargs: Any) -> Any:
    return _delegate("build_classic_update_workflow", *args, **kwargs)


def build_application_services(*args: Any, **kwargs: Any) -> Any:
    return _delegate("build_application_services", *args, **kwargs)


async def execute_cli_workflow(*args: Any, **kwargs: Any) -> Any:
    from .composition_cli import execute_cli_workflow as execute

    return await execute(*args, **kwargs)


_FACADE_DEFAULTS = {
    name: globals()[name]
    for name in _RUNTIME_BUILDER_NAMES
}
_RUNTIME_ORIGINALS = {
    name: getattr(_runtime, name)
    for name in _RUNTIME_BUILDER_NAMES
}
_RUNTIME_PATCHABLE_NAMES = frozenset(dir(_runtime))
_RUNTIME_DEFAULTS = {
    name: getattr(_runtime, name)
    for name in _RUNTIME_PATCHABLE_NAMES
}
__all__ = [name for name in dir(_runtime) if not name.startswith("_")] + list(
    _RUNTIME_BUILDER_NAMES
)


def build_installation_lifecycle_service(repository_root: Path | None = None) -> Any:
    from .composition_lifecycle import build_installation_lifecycle_service as implementation

    return implementation(repository_root)


def build_migration_preview_service(repository_root: Path | None = None) -> Any:
    from .composition_lifecycle import build_migration_preview_service as implementation

    return implementation(repository_root)


def build_migration_admission_service(repository_root: Path | None = None) -> Any:
    from .composition_lifecycle import build_migration_admission_service as implementation

    return implementation(repository_root)


async def prepare_setup_selection_state(lifecycle, plan, request, *, operation_lease=None, consent=None, recovery=False):
    from .composition_lifecycle import prepare_setup_selection_state as implementation

    backend = _runtime.resolve_runtime_profile(plan.service_preset, request).backend
    return await implementation(lifecycle, plan, backend, build_process_runner(), operation_lease=operation_lease,
                                consent=consent, recovery=recovery)


async def complete_setup_selection_state(state, request):
    from .composition_lifecycle import complete_setup_selection_state as implementation

    if not state.observation_required:
        return
    backend = _runtime.resolve_runtime_profile(state.plan.service_preset, request).backend
    await implementation(state, backend, build_process_runner())


def build_component_update_execution(*args: Any, **kwargs: Any) -> Any:
    from .composition_lifecycle import build_component_update_execution as build

    return build(*args, classic_workflow_factory=build_classic_update_workflow, **kwargs)



def build_component_update_journal(lifecycle: Any) -> Any:
    from .composition_lifecycle import build_component_update_journal as build

    return build(lifecycle)


def build_portainer_upgrade(*args: Any, **kwargs: Any) -> Any:
    from .composition_lifecycle import build_portainer_upgrade as build

    return build(*args, resolve_profile=_runtime.resolve_runtime_profile,
                 required_secret=_runtime._required_operator_secret_value, **kwargs)


def build_portainer_upgrade_journal(lifecycle: Any) -> Any:
    from .composition_lifecycle import build_portainer_upgrade_journal as build

    return build(lifecycle)


def product_successors(target: str) -> Any:
    from .composition_product import product_successors as resolve

    return resolve(target)


def build_product_upgrade(*, adoption_file=None, lifecycle=None) -> Any:
    from .composition_product import build_product_upgrade as build

    return build(adoption_file=adoption_file, lifecycle=lifecycle, runtime_factory=_runtime,
                 platform_factory=build_platform_services,
                 deployment_factory=build_deployment_services_for_provider)


def ensure_product_mutation_available() -> None:
    from .adapters.lifecycle.desired_images import require_settled_product
    from .project_paths import default_project_paths

    require_settled_product(default_project_paths().repository_root)


async def run_installation_cli_operation(*args: Any, **kwargs: Any) -> Any:
    """Compose installation-owned CLI delegation without concrete CLI imports."""
    from .composition_operation import run_operation_cli

    return await run_operation_cli(*args, **kwargs)


def preview_installation_routes(lifecycle, plan):
    """Read-only desired route projection; no executable-path/runtime composition."""
    from .composition_profile import preview_installation_routes as implementation

    return implementation(lifecycle, plan)


def legacy_full_setup_available(lifecycle):
    from .composition_profile import legacy_full_setup_available as implementation

    return implementation(lifecycle)
