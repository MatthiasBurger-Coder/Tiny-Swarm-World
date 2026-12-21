"""Setup and aggregate application composition boundary.

Concrete setup service construction lives in this focused
infrastructure module. Runtime compatibility symbols are refreshed before
calls so legacy facade patch points remain effective.
"""

from __future__ import annotations

from collections.abc import Callable
from contextvars import ContextVar

from tiny_swarm_world.application.services.platform.host.prepare_host import HostPreparationService

from . import composition_operation as operation
from .composition_selection import selection_options, includes_service, persisted_setup_plan

from tiny_swarm_world.domain.lifecycle.selection import SelectionPlan

import asyncio


from .composition_runtime import (
    AGGREGATE_INSTANCE,
    ApplicationServices,
    ArtifactWorkflowResult,
    ComposeFileRepositoryYaml,
    ConfigurationValidationService,
    DEFAULT_SETUP_SERVICE_PROFILE,
    LiveConsent,
    LocalFileStorage,
    NodeProviderSelectionRequest,
    PortUI,
    PreflightResult,
    STATUS_ERROR,
    ServiceStackProfile,
    SetupServices,
    SetupWorkflow,
    SetupWorkflowPhase,
    SetupWorkflowResult,
    SetupWorkflows,
    StaticArtifactContractPreflight,
    _build_artifact_readiness_gate,
    _build_deployment_services_for_request,
    _build_method_trace_sink,
    _build_platform_services_for_request,
    _build_preflight_service_for_request,
    _build_workflow_progress_sink,
    _new_installation_trace_correlation_id,
    _operator_config_float,
    _operator_config_int,
    _setup_result_status,
    build_artifact_services_for_provider,
    build_host_preparation_service,
    default_installation_plan,
    default_project_paths,
)
from . import composition_runtime as _runtime

_BOUNDARY_FUNCTION_NAMES = frozenset(["run_setup_with_terminal_status","build_setup_services","build_application_services"])
_RUNTIME_SYMBOL_NAMES = frozenset(["AGGREGATE_INSTANCE","ApplicationServices","ArtifactWorkflowResult","ComposeFileRepositoryYaml","ConfigurationValidationService","DEFAULT_SETUP_SERVICE_PROFILE","LiveConsent","LocalFileStorage","NodeProviderSelectionRequest","PortUI","PreflightResult","STATUS_ERROR","ServiceStackProfile","SetupServices","SetupWorkflow","SetupWorkflowPhase","SetupWorkflowResult","SetupWorkflows","StaticArtifactContractPreflight","_build_artifact_readiness_gate","_build_deployment_services_for_request","_build_method_trace_sink","_build_platform_services_for_request","_build_preflight_service_for_request","_build_workflow_progress_sink","_new_installation_trace_correlation_id","_operator_config_float","_operator_config_int","_setup_result_status","build_artifact_services_for_provider","build_host_preparation_service","default_installation_plan","default_project_paths","run_setup_with_terminal_status","build_setup_services","build_application_services"])


def _refresh_runtime_symbols() -> None:
    for name in _RUNTIME_SYMBOL_NAMES:
        if name not in _BOUNDARY_FUNCTION_NAMES:
            globals()[name] = getattr(_runtime, name)


_refresh_runtime_symbols()


setup_host_factory: ContextVar[Callable[[LiveConsent], HostPreparationService] | None] = (
    ContextVar("setup_host_factory", default=None)
)


async def run_setup_with_terminal_status(
    live_consent: LiveConsent, action: str,
    service_profile: ServiceStackProfile | str = DEFAULT_SETUP_SERVICE_PROFILE,
    node_provider_request: NodeProviderSelectionRequest | None = None,
    allow_wsl_windows_filesystem: bool = False, selection_plan: SelectionPlan | None = None,
    operation_lease: operation.InstallationLease | None = None,
    profile_operation=None,
) -> SetupWorkflowResult:
    if not live_consent.accepted:
        raise ValueError('setup run requires accepted live consent')
    return await operation.run_setup_operation(default_project_paths().repository_root, operation_lease,
        lambda admitted: _run_setup_with_terminal_status(live_consent, action, service_profile,
            node_provider_request, allow_wsl_windows_filesystem, selection_plan, admitted, profile_operation),
        **({"profile_operation": profile_operation} if profile_operation is not None else {}))


async def _run_setup_with_terminal_status(
    live_consent: LiveConsent,
    action: str,
    service_profile: ServiceStackProfile | str = DEFAULT_SETUP_SERVICE_PROFILE,
    node_provider_request: NodeProviderSelectionRequest | None = None,
    allow_wsl_windows_filesystem: bool = False,
    selection_plan: SelectionPlan | None = None,
    operation_lease: operation.InstallationLease | None = None,
    profile_operation=None,
) -> SetupWorkflowResult:
    if not live_consent.accepted:
        raise ValueError("setup run requires accepted live consent")

    # Resolve the established facade at call time so legacy integrations and
    # tests that patch composition builders continue to observe this boundary.
    from . import composition as facade

    facade.ensure_product_mutation_available()
    ui = facade.build_setup_ui()
    ui.start_in_thread()
    try:
        services = facade.build_setup_services(
            live_consent,
            service_profile=service_profile,
            node_provider_request=node_provider_request,
            allow_wsl_windows_filesystem=allow_wsl_windows_filesystem,
            ui=ui,
            configuration_validation=facade.build_configuration_validation_service(),
            **({"selection_plan": selection_plan} if selection_plan is not None else {}),
            operation_lease=operation_lease,
            **({"profile_operation": profile_operation} if profile_operation is not None else {}),
        )
        match action:
            case "run":
                result = await services.workflows.run.run()
            case _:
                raise ValueError(f"Unsupported setup workflow action: {action}")
        ui.update_status(
            AGGREGATE_INSTANCE,
            task="setup run",
            step="finished",
            result=_setup_result_status(result),
        )
        return result
    except asyncio.CancelledError:
        ui.update_status(
            AGGREGATE_INSTANCE,
            task="setup run",
            step="cancelled",
            result=STATUS_ERROR,
        )
        raise
    except Exception:
        ui.update_status(
            AGGREGATE_INSTANCE,
            task="setup run",
            step="exception",
            result=STATUS_ERROR,
        )
        raise
    finally:
        if ui.ui_thread is not None:
            await ui.ui_thread

def build_setup_services(
    live_consent: LiveConsent,
    service_profile: ServiceStackProfile | str = DEFAULT_SETUP_SERVICE_PROFILE,
    node_provider_request: NodeProviderSelectionRequest | None = None,
    ui: PortUI | None = None,
    configuration_validation: ConfigurationValidationService | None = None,
    allow_wsl_windows_filesystem: bool = False,
    selection_plan: SelectionPlan | None = None,
    operation_lease: operation.InstallationLease | None = None,
    profile_operation=None,
) -> SetupServices:
    import os
    from tiny_swarm_world.infrastructure.adapters.repositories.installer_configuration_repository import InstallerConfigurationRepository

    if selection_plan is None:
        selection_plan = persisted_setup_plan()
        if selection_plan is not None:
            service_profile = selection_plan.service_preset
    setup_environment = dict(os.environ)
    project_paths = default_project_paths()
    selected_service_profile = ServiceStackProfile(service_profile)
    resolved_services = None if selection_plan is None else selection_plan.resolved_services
    selection_kwargs = selection_options(resolved_services, None if selection_plan is None else selection_plan.service_exposure)
    if configuration_validation is not None and resolved_services is not None:
        configuration_validation = configuration_validation.for_scopes(set(resolved_services) | {"platform", "deployment"})
    preflight = _build_preflight_service_for_request(
        selected_service_profile,
        node_provider_request,
        configuration_validation=configuration_validation,
        project_paths=project_paths,
        allow_wsl_windows_filesystem=allow_wsl_windows_filesystem,
        **selection_kwargs,
        recover_scoped_setup=bool(getattr(profile_operation, "recovery", False)),
    )
    artifact_compose_repository = ComposeFileRepositoryYaml(
        project_paths=project_paths,
        service_profile=selected_service_profile,
        **selection_kwargs,
    )
    from tiny_swarm_world.domain.deployment import service_stack_contracts_for_profile

    artifact_compose_repository.validate_and_snapshot(tuple(
        contract.stack_name for contract in service_stack_contracts_for_profile(selected_service_profile, resolved_services)
    ))
    artifact_contract_preflight = StaticArtifactContractPreflight(
        compose_repository=artifact_compose_repository,
        storage=LocalFileStorage(),
    )
    artifact_readiness_gate = _build_artifact_readiness_gate(
        project_paths,
        node_provider_request,
        **selection_kwargs,
    )
    factory = setup_host_factory.get()
    host_preparation = (
        factory(live_consent) if factory is not None
        else build_host_preparation_service(live_consent, **selection_kwargs)
    )
    trace_correlation_id = _new_installation_trace_correlation_id()
    workflow_progress = _build_workflow_progress_sink(ui)
    platform = _build_platform_services_for_request(
        service_profile,
        live_consent,
        node_provider_request,
        ui=ui,
        trace_correlation_id=trace_correlation_id,
        **({"profile_operation": profile_operation} if profile_operation is not None else {}),
        allow_wsl_windows_filesystem=allow_wsl_windows_filesystem,
        **selection_kwargs,
    )
    artifacts = build_artifact_services_for_provider(
        node_provider_request=node_provider_request,
        ui=ui,
        progress=workflow_progress,
        **selection_kwargs,
    )
    deployment = _build_deployment_services_for_request(
        **({"profile_operation": profile_operation} if profile_operation is not None else {}),
        service_profile=service_profile,
        node_provider_request=node_provider_request,
        ui=ui,
        progress=workflow_progress,
        **selection_kwargs,
    )
    def compose_operation(platform, deployment):
        method_trace = _build_method_trace_sink(ui)
        static_preflight_result: PreflightResult | None = None
        artifact_bootstrap_result: ArtifactWorkflowResult | None = None

        async def run_artifact_contract_preflight() -> PreflightResult:
            nonlocal static_preflight_result
            InstallerConfigurationRepository.validate_environment(
                setup_environment,
                stack_names=tuple(contract.stack_name for contract in service_stack_contracts_for_profile(selected_service_profile, resolved_services)),
                include_setup=True,
                deferred_keys=(("TSW_JENKINS_ADMIN_PASSWORD",)
                               if selected_service_profile is ServiceStackProfile.SERVICE_ACCESS and includes_service(resolved_services, "infisical") else ()),
            )
            for workflow in (deployment.workflows.bootstrap, deployment.workflows.apply):
                prepare = getattr(workflow, "prepare_configuration", None)
                if callable(prepare):
                    await prepare()
            static_preflight_result = artifact_contract_preflight.run()
            return static_preflight_result

        async def run_artifact_bootstrap():
            nonlocal artifact_bootstrap_result
            artifact_bootstrap_result = await artifacts.workflows.prepare.run_bootstrap()
            return artifact_bootstrap_result

        def run_artifact_readiness_gate() -> PreflightResult:
            return artifact_readiness_gate.run(
                static_preflight=static_preflight_result,
                artifact_bootstrap=artifact_bootstrap_result,
            )

        def traced_phase(name: str, runner) -> SetupWorkflowPhase:
            return SetupWorkflowPhase(
                name,
                runner,
                method_trace=method_trace,
                trace_correlation_id=trace_correlation_id,
            )

        return SetupServices(
            workflows=SetupWorkflows(
                run=SetupWorkflow(
                    (
                        traced_phase("preflight", lambda: preflight.run(live_consent)),
                        traced_phase(
                            "artifact contract preflight",
                            run_artifact_contract_preflight,
                        ),
                        traced_phase("host prepare", host_preparation.prepare),
                        traced_phase("host verify", host_preparation.verify),
                        traced_phase("platform init", lambda: platform.workflows.init.run()),
                        traced_phase(
                            "platform reconcile",
                            lambda: platform.workflows.reconcile.run(),
                        ),
                        traced_phase(
                            "cluster docker",
                            lambda: platform.workflows.cluster.docker.run(),
                        ),
                        traced_phase(
                            "cluster swarm bootstrap",
                            lambda: platform.workflows.cluster.swarm_bootstrap.run(),
                        ),
                        traced_phase(
                            "cluster verify",
                            lambda: platform.workflows.cluster.verify.run(),
                        ),
                        traced_phase(
                            "platform expose",
                            lambda: platform.workflows.expose.run(),
                        ),
                        traced_phase(
                            "deployment bootstrap",
                            lambda: deployment.workflows.bootstrap.run(),
                        ),
                        traced_phase("artifact bootstrap", run_artifact_bootstrap),
                        traced_phase("artifact readiness gate", run_artifact_readiness_gate),
                        traced_phase(
                            "artifacts prepare",
                            lambda: artifacts.workflows.prepare.run_after_bootstrap(
                                artifact_bootstrap_result
                            ),
                        ),
                        traced_phase(
                            "artifacts verify",
                            lambda: artifacts.workflows.verify.run(),
                        ),
                        traced_phase(
                            "deployment apply",
                            lambda: deployment.workflows.apply.run(),
                        ),
                        traced_phase(
                            "deployment verify",
                            lambda: deployment.workflows.verify.run(),
                        ),
                        traced_phase("platform verify", lambda: platform.workflows.verify.run()),
                    ),
                    live_consent=live_consent,
                    progress=workflow_progress,
                    method_trace=method_trace,
                    trace_correlation_id=trace_correlation_id,
                    installation_plan=default_installation_plan() if selection_plan is None else None,
                    timeout_seconds=_operator_config_float(
                        "TSW_SETUP_WORKFLOW_TIMEOUT_SECONDS",
                        3600.0,
                        minimum=1.0,
                    ),
                    heartbeat_interval_seconds=_operator_config_float(
                        "TSW_SETUP_HEARTBEAT_INTERVAL_SECONDS",
                        30.0,
                        minimum=1.0,
                    ),
                    max_concurrency=_operator_config_int(
                        "TSW_SETUP_MAX_CONCURRENCY",
                        2,
                        minimum=1,
                    ),
                )
            )
        )

    def compose_admitted(admitted):
        if selection_plan is not None and profile_operation is None:
            from tiny_swarm_world.application.ports.lifecycle import LifecycleStateError
            from tiny_swarm_world.infrastructure.adapters.lifecycle.manifest import JsonManifestRepository
            existing = JsonManifestRepository(project_paths.repository_root / '.tiny-swarm-world/installation/manifest.json').load().manifest
            if existing is None:
                raise LifecycleStateError('Selective fresh setup requires its actual admitted scoped profile context.')
        return compose_operation(operation.private_services(platform, admitted),
                                 operation.private_services(deployment, admitted))

    services = compose_operation(platform, deployment)
    return operation.setup_services(
        services, project_paths.repository_root, compose_admitted, operation_lease,
        **({"profile_operation": profile_operation} if profile_operation is not None else {}),
    )


def build_classic_update_workflow(
    service_profile: ServiceStackProfile | str = DEFAULT_SETUP_SERVICE_PROFILE,
    node_provider_request: NodeProviderSelectionRequest | None = None,
) -> operation.ClassicUpdateWorkflow:
    from . import composition as facade

    return operation.build_classic_workflow(facade, _runtime, default_project_paths,
                                             service_profile, node_provider_request)


def build_application_services(
    live_consent: LiveConsent | None = None,
    service_profile: ServiceStackProfile | str = DEFAULT_SETUP_SERVICE_PROFILE,
    node_provider_request: NodeProviderSelectionRequest | None = None,
    ui: PortUI | None = None,
    allow_wsl_windows_filesystem: bool = False,
) -> ApplicationServices:
    return ApplicationServices(
        platform=_build_platform_services_for_request(
            service_profile,
            live_consent,
            node_provider_request,
            ui=ui,
            allow_wsl_windows_filesystem=allow_wsl_windows_filesystem,
        ),
        artifacts=build_artifact_services_for_provider(
            node_provider_request=node_provider_request
        ),
        deployment=_build_deployment_services_for_request(
            service_profile=service_profile,
            node_provider_request=node_provider_request,
            ui=ui,
        ),
    )


_BOUNDARY_DEFAULTS = {
    name: globals()[name]
    for name in _BOUNDARY_FUNCTION_NAMES
}
