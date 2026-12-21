"""Deployment composition boundary.

Concrete deployment service construction lives in this focused
infrastructure module. Runtime compatibility symbols are refreshed before
calls so legacy facade patch points remain effective.
"""

from __future__ import annotations

from tiny_swarm_world.infrastructure.adapters.lifecycle.installation_operation_lock import locked_services

from tiny_swarm_world.domain.deployment.service_stack_contract import ServiceStackContract

from .composition_selection import persisted_service_exposure, persisted_runtime_selection, selection_options, includes_service, selected_secret_entries, uses_infisical_setup
from .composition_deployment_selection import minimal_apply_checks
from . import composition_deployment_policy as deployment_policy
from .composition_deployment_policy import (
    HostEnvironmentDetector, HostEnvironmentKind as HostEnvironmentKind, NativeLinuxHostPreparation, VerifyHostPrerequisites,
    InternalSwaggerReadinessCheck,
)

from tiny_swarm_world.infrastructure.adapters.repositories.secret_manifest_yaml_repository import SecretManifestYamlRepository

from collections.abc import Mapping
from functools import partial

from tiny_swarm_world.infrastructure.adapters.clients.docker_swarm_runtime import DockerSwarmRuntime

from tiny_swarm_world.application.services.deployment.ensure_external_swarm_secret import (
    EnsureExternalSwarmSecret,
)
from tiny_swarm_world.application.services.deployment.verify_external_swarm_input import (
    VerifyExternalSwarmInput,
)
from tiny_swarm_world.domain.configuration.configuration_contract import (
    validate_traefik_htpasswd,
)

from .composition_configuration import TRAEFIK_GUI_USERS_HTPASSWD_ENVIRONMENT
from .composition_runtime import (
    ComposeFileRepositoryYaml,
    DEFAULT_DEPLOYMENT_VERIFY_TIMEOUT_SECONDS,
    DEFAULT_PORTAINER_ENDPOINT_NAME,
    DEFAULT_PORTAINER_STACK_REQUEST_TIMEOUT_SECONDS,
    DEFAULT_SETUP_SERVICE_PROFILE,
    DEFAULT_TRAEFIK_GUI_USERS_SECRET_NAME,
    DEFAULT_TRAEFIK_TLS_CERT_SECRET_NAME,
    DEFAULT_TRAEFIK_TLS_KEY_SECRET_NAME,
    DEPLOYMENT_VERIFY_TIMEOUT_ENVIRONMENT,
    DeploymentApplyStep,
    DeploymentApplyWorkflow,
    DeploymentPreApplyStep,
    DeploymentServices,
    DeploymentVerifyWorkflow,
    DeploymentWorkflowKind,
    DeploymentWorkflows,
    EndpointReadinessCheck,
    EnsureNexusAdminAccess,
    EnsurePortainerAdminAccess,
    EnsurePortainerEndpoint,
    EnsureSonarqubeAdminAccess,
    EnsureSwarmStack,
    InfisicalCliClient,
    InfisicalSecretSyncStep,
    LXC_BACKEND_REQUIRED_REASON,
    LocalFileStorage,
    LxcPortainerAdminClient,
    LxcPortainerHttpClient,
    LxcSwarmRuntime,
    ManagedLxcBackend,
    NodeProviderSelectionRequest,
    PORTAINER_STACK_REQUEST_TIMEOUT_ENVIRONMENT,
    PortUI,
    PortWorkflowProgress,
    RoutingEvidenceLocalRepository,
    SecretConsumptionVerifier,
    SecretDiscoveryStep,
    SecretEvidenceWriter,
    SecretManifestRenderer,
    ServiceStackProfile,
    SonarqubeHttpClient,
    TRAEFIK_GUI_USERS_SECRET_NAME_ENVIRONMENT,
    TRAEFIK_TLS_CERT_SECRET_NAME_ENVIRONMENT,
    TRAEFIK_TLS_KEY_SECRET_NAME_ENVIRONMENT,
    WriteEffectiveAccessModelEvidence,
    _BlockedDeploymentWorkflow,
    _LXC_SUPPORTED_BACKENDS,
    _PrepareLxcStackAssets,
    _default_node_provider_request,
    _deployment_stack_environment,
    _infisical_apply_readiness_steps,
    _infisical_bootstrap_steps,
    _infisical_secret_seed_steps,
    _local_http_url,
    _lxc_backend_for_provider_request,
    _operator_config_float,
    _operator_config_int,
    _operator_config_value,
    _operator_secret_value,
    _prioritize_infisical_apply_steps,
    _self_hosted_infisical_url,
    _with_infisical_post_apply_steps,
    _with_post_stack_steps,
    backend_cli,
    build_process_runner,
    cast,
    default_project_paths,
    os,
    service_stack_contracts_for_profile,
    shutil,
)
from . import composition_runtime as _runtime

_BOUNDARY_FUNCTION_NAMES = frozenset(["build_deployment_services_for_provider","build_lxc_deployment_services"])
_TRAEFIK_GUI_USERS_EXTERNAL_SECRET_TARGET = "deployment:traefik-gui-input"
_RUNTIME_SYMBOL_NAMES = frozenset(["ComposeFileRepositoryYaml","DEFAULT_DEPLOYMENT_VERIFY_TIMEOUT_SECONDS","DEFAULT_PORTAINER_ENDPOINT_NAME","DEFAULT_PORTAINER_STACK_REQUEST_TIMEOUT_SECONDS","DEFAULT_SETUP_SERVICE_PROFILE","DEFAULT_TRAEFIK_GUI_USERS_SECRET_NAME","DEFAULT_TRAEFIK_TLS_CERT_SECRET_NAME","DEFAULT_TRAEFIK_TLS_KEY_SECRET_NAME","DEPLOYMENT_VERIFY_TIMEOUT_ENVIRONMENT","DeploymentApplyStep","DeploymentApplyWorkflow","DeploymentPreApplyStep","DeploymentServices","DeploymentVerifyWorkflow","DeploymentWorkflowKind","DeploymentWorkflows","EndpointReadinessCheck","EnsureNexusAdminAccess","EnsurePortainerAdminAccess","EnsurePortainerEndpoint","EnsureSonarqubeAdminAccess","EnsureSwarmStack","InfisicalCliClient","InfisicalSecretSyncStep","LXC_BACKEND_REQUIRED_REASON","LocalFileStorage","LxcPortainerAdminClient","LxcPortainerHttpClient","LxcSwarmRuntime","ManagedLxcBackend","NodeProviderSelectionRequest","PORTAINER_STACK_REQUEST_TIMEOUT_ENVIRONMENT","PortUI","PortWorkflowProgress","RoutingEvidenceLocalRepository","SecretConsumptionVerifier","SecretDiscoveryStep","SecretEvidenceWriter","SecretManifestRenderer","SecretManifestYamlRepository","ServiceStackProfile","SonarqubeHttpClient","TRAEFIK_GUI_USERS_SECRET_NAME_ENVIRONMENT","TRAEFIK_TLS_CERT_SECRET_NAME_ENVIRONMENT","TRAEFIK_TLS_KEY_SECRET_NAME_ENVIRONMENT","WriteEffectiveAccessModelEvidence","_BlockedDeploymentWorkflow","_LXC_SUPPORTED_BACKENDS","_PrepareLxcStackAssets","_default_node_provider_request","_deployment_stack_environment","_infisical_apply_readiness_steps","_infisical_bootstrap_steps","_infisical_secret_seed_steps","_local_http_url","_lxc_backend_for_provider_request","_operator_config_float","_operator_config_int","_operator_config_value","_operator_secret_value","_prioritize_infisical_apply_steps","_self_hosted_infisical_url","_with_infisical_post_apply_steps","_with_post_stack_steps","backend_cli","build_process_runner","cast","default_project_paths","os","service_stack_contracts_for_profile","shutil","build_deployment_services_for_provider","build_lxc_deployment_services"])


def _refresh_runtime_symbols() -> None:
    for name in _RUNTIME_SYMBOL_NAMES:
        if name not in _BOUNDARY_FUNCTION_NAMES:
            globals()[name] = getattr(_runtime, name)


_refresh_runtime_symbols()


def build_deployment_services_for_provider(
    service_profile: ServiceStackProfile | str = DEFAULT_SETUP_SERVICE_PROFILE,
    node_provider_request: NodeProviderSelectionRequest | None = None,
    ui: PortUI | None = None,
    progress: PortWorkflowProgress | None = None,
    image_overrides: Mapping[str, str] | None = None,
    update_stack_name: str | None = None,
    resolved_services: tuple[str, ...] | None = None,
    service_exposure: Mapping[str, str] | None = None,
    profile_operation=None,
) -> DeploymentServices:
    provider_request = node_provider_request or _default_node_provider_request()
    backend = _lxc_backend_for_provider_request(provider_request)
    backend_executable = None if backend is None else backend_cli(backend)
    if backend is not None and backend in _LXC_SUPPORTED_BACKENDS and backend_executable is not None and shutil.which(backend_executable):
        return build_lxc_deployment_services(
            service_profile=service_profile,
            backend=backend,
            ui=ui,
            progress=progress,
            image_overrides=image_overrides,
            update_stack_name=update_stack_name,
            **({"profile_operation": profile_operation} if profile_operation is not None else {}),
            **selection_options(resolved_services, service_exposure),
        )
    return locked_services(DeploymentServices(
        workflows=DeploymentWorkflows(
            bootstrap=cast(
                DeploymentApplyWorkflow,
                _BlockedDeploymentWorkflow(
                    DeploymentWorkflowKind.BOOTSTRAP,
                    LXC_BACKEND_REQUIRED_REASON,
                ),
            ),
            apply=cast(
                DeploymentApplyWorkflow,
                _BlockedDeploymentWorkflow(
                    DeploymentWorkflowKind.APPLY,
                    LXC_BACKEND_REQUIRED_REASON,
                ),
            ),
            verify=cast(
                DeploymentVerifyWorkflow,
                _BlockedDeploymentWorkflow(
                    DeploymentWorkflowKind.VERIFY,
                    LXC_BACKEND_REQUIRED_REASON,
                ),
            ),
        )
    ), default_project_paths().repository_root, 'deployment',
       **({'profile_operation': profile_operation} if profile_operation is not None else {}))
def build_lxc_deployment_services(
    *,
    backend: ManagedLxcBackend,
    service_profile: ServiceStackProfile | str = DEFAULT_SETUP_SERVICE_PROFILE,
    ui: PortUI | None = None,
    progress: PortWorkflowProgress | None = None,
    image_overrides: Mapping[str, str] | None = None,
    update_stack_name: str | None = None,
    resolved_services: tuple[str, ...] | None = None,
    service_exposure: Mapping[str, str] | None = None,
    profile_operation=None,
) -> DeploymentServices:
    service_profile, resolved_services = persisted_runtime_selection(service_profile, resolved_services)
    service_exposure = persisted_service_exposure(resolved_services, service_exposure)
    project_paths = default_project_paths()
    prerequisite_checks = deployment_policy.host_prerequisites(
        HostEnvironmentDetector, NativeLinuxHostPreparation, VerifyHostPrerequisites)
    local_file_storage = LocalFileStorage()
    selected_service_profile = ServiceStackProfile(service_profile)
    service_stack_contracts = service_stack_contracts_for_profile(selected_service_profile, resolved_services, service_exposure=service_exposure)
    if update_stack_name is not None:
        service_stack_contracts = tuple(
            contract
            for contract in service_stack_contracts
            if contract.stack_name == update_stack_name
        )
        if not service_stack_contracts:
            raise ValueError(f"unknown update stack: {update_stack_name}")
    from tiny_swarm_world.infrastructure.adapters.lifecycle.desired_images import effective_image_environment, require_settled_updates, apply_desired_stack_images

    if update_stack_name is None:
        require_settled_updates(project_paths.repository_root)
    effective_environment = effective_image_environment(os.environ, project_paths.repository_root)
    compose_repository = ComposeFileRepositoryYaml(
        project_paths=project_paths,
        service_profile=selected_service_profile,
        environment=effective_environment,
        transition_overrides=image_overrides,
        **selection_options(resolved_services, service_exposure),
    )
    effective_environment.update(image_overrides or {})
    compose_repository.validate_and_snapshot(
        tuple(contract.stack_name for contract in service_stack_contracts)
    )
    routing_evidence_step = WriteEffectiveAccessModelEvidence(
        effective_access_model_repository=compose_repository,
        routing_evidence_repository=RoutingEvidenceLocalRepository(
            project_paths=project_paths,
        ),
        service_profile=selected_service_profile,
    )
    traefik_tls_cert_secret_name = _operator_config_value(
        TRAEFIK_TLS_CERT_SECRET_NAME_ENVIRONMENT,
        DEFAULT_TRAEFIK_TLS_CERT_SECRET_NAME,
    )
    traefik_tls_key_secret_name = _operator_config_value(
        TRAEFIK_TLS_KEY_SECRET_NAME_ENVIRONMENT,
        DEFAULT_TRAEFIK_TLS_KEY_SECRET_NAME,
    )
    from tiny_swarm_world.infrastructure.adapters.ingress.local_tls_contract_resolver import (
        LocalTlsContractResolver,
    )
    from tiny_swarm_world.infrastructure.adapters.ingress.tls_state import (
        canonical_tls_state_root,
    )

    lxc_swarm_runtime = LxcSwarmRuntime(
        backend=backend,
        process_runner=build_process_runner(),
        project_paths=project_paths,
        service_access_dashboard_renderer=compose_repository.render_service_access_dashboard,
        portainer_admin_password=_operator_secret_value("TSW_PORTAINER_ADMIN_PASSWORD"),
        traefik_tls_cert_secret_name=traefik_tls_cert_secret_name,
        traefik_tls_key_secret_name=traefik_tls_key_secret_name,
        tls_contract_resolver=LocalTlsContractResolver(
            state_root=canonical_tls_state_root(),
            certificate_secret_name=traefik_tls_cert_secret_name,
            private_key_secret_name=traefik_tls_key_secret_name,
        ),
        verified_reconcile=profile_operation is not None and update_stack_name is None,
    )
    swarm_runtime = DockerSwarmRuntime(delegate=lxc_swarm_runtime)
    stack_environment = _deployment_stack_environment(selected_service_profile, resolved_services) if resolved_services is not None else _deployment_stack_environment(selected_service_profile)
    for contract in service_stack_contracts:
        stack_environment.setdefault(contract.stack_name, {})
    apply_desired_stack_images(stack_environment, effective_environment)
    secret_manifest_entries = (
        SecretManifestRenderer(SecretManifestYamlRepository(
            project_paths.config_root / "secrets" / "infisical-secrets.yaml"
        )).run()
        if uses_infisical_setup(selected_service_profile, update_stack_name, resolved_services)
        else ()
    )
    secret_manifest_entries = selected_secret_entries(secret_manifest_entries, stack_environment, resolved_services)
    infisical_cli_client = None
    infisical_secret_sync_step = None
    if uses_infisical_setup(selected_service_profile, update_stack_name, resolved_services):
        infisical_cli_client = InfisicalCliClient(base_url=_self_hosted_infisical_url())
        infisical_secret_sync_step = InfisicalSecretSyncStep(
            cli=infisical_cli_client,
            storage=local_file_storage,
            manifest_entries=secret_manifest_entries,
            process_environment=effective_environment,
        )
    portainer_admin_client = LxcPortainerAdminClient(backend=backend)
    portainer_client = LxcPortainerHttpClient(
        backend=backend,
        username="admin",
        password=_operator_secret_value("TSW_PORTAINER_ADMIN_PASSWORD"),
        stack_request_timeout_seconds=_operator_config_int(
            PORTAINER_STACK_REQUEST_TIMEOUT_ENVIRONMENT,
            DEFAULT_PORTAINER_STACK_REQUEST_TIMEOUT_SECONDS,
            minimum=1,
        ),
    )
    stack_steps = _build_stack_steps(service_stack_contracts, compose_repository, swarm_runtime,
                                    stack_environment, infisical_secret_sync_step, update_stack_name)
    deployment_policy.managed_stack_steps(stack_steps, profile_operation,
        root=project_paths.repository_root, client=portainer_client, runtime=lxc_swarm_runtime,
        repository=compose_repository, backend=backend, swarm=swarm_runtime)
    bootstrap_steps: tuple[DeploymentApplyStep, ...] = () if update_stack_name is not None else (
        stack_steps["portainer"],
        EnsurePortainerAdminAccess(
            portainer_admin_client=portainer_admin_client,
            username="admin",
            password=_operator_secret_value("TSW_PORTAINER_ADMIN_PASSWORD"),
            max_attempts=60,
            wait_seconds=5,
            ui=ui,
        ),
        EnsurePortainerEndpoint(
            portainer_client=portainer_client,
            endpoint_name=DEFAULT_PORTAINER_ENDPOINT_NAME,
        ),
        *((stack_steps["nexus"],) if "nexus" in stack_steps else ()),
    )
    application_steps: tuple[object, ...] = tuple(
        stack_steps[contract.stack_name]
        for contract in service_stack_contracts
        if update_stack_name is not None
        or contract.stack_name not in {"portainer", "nexus", "traefik"}
    )
    if _uses_ingress(selected_service_profile, update_stack_name, resolved_services):
        application_steps = _prioritize_infisical_apply_steps(
            (*((stack_steps["traefik"],) if "traefik" in stack_steps else ()), *application_steps)
        )
    if any(contract.stack_name == "sonarqube" for contract in service_stack_contracts):
        sonarqube_admin_step = EnsureSonarqubeAdminAccess(
            sonarqube_client=SonarqubeHttpClient(
                _operator_config_value(
                    "TSW_SONARQUBE_URL",
                    _local_http_url("localhost", "12000"),
                )
            ),
            username=_operator_config_value("TSW_SONARQUBE_ADMIN_USERNAME", "admin"),
            password=_operator_secret_value("TSW_SONARQUBE_ADMIN_PASSWORD"),
            progress=progress,
        )
        application_steps = _with_post_stack_steps(
            application_steps,
            "sonarqube",
            (sonarqube_admin_step,),
        )
    service_stack_by_name = {contract.stack_name: contract for contract in service_stack_contracts}
    infisical_apply_readiness_steps = (
        _infisical_apply_readiness_steps(
            selected_service_profile,
            service_stack_by_name=service_stack_by_name,
        )
        if update_stack_name is None and includes_service(resolved_services, "infisical")
        else ()
    )
    infisical_secret_management_steps: tuple[object, ...] = ()
    infisical_seed_steps: tuple[object, ...] = ()
    if infisical_secret_sync_step is not None and infisical_cli_client is not None:
        infisical_bootstrap_steps = _infisical_bootstrap_steps(
            selected_service_profile,
            cli=infisical_cli_client,
            swarm_runtime=lxc_swarm_runtime,
        )
        secret_discovery_step = SecretDiscoveryStep(
            storage=local_file_storage,
            manifest_entries=secret_manifest_entries,
        )
        secret_consumption_step = SecretConsumptionVerifier(
            manifest_entries=secret_manifest_entries,
            stack_environment=stack_environment,
            non_stack_consumer_refs={
                "TSW_NEXUS_ADMIN_PASSWORD": EnsureNexusAdminAccess.verification_target_id,
                "TSW_PORTAINER_ADMIN_PASSWORD": EnsurePortainerAdminAccess.verification_target_id,
                "TSW_SONARQUBE_ADMIN_PASSWORD": EnsureSonarqubeAdminAccess.verification_target_id,
            },
        )
        secret_evidence_step = SecretEvidenceWriter(
            storage=local_file_storage,
            discovery=secret_discovery_step,
            sync=infisical_secret_sync_step,
            consumption=secret_consumption_step,
        )
        infisical_secret_management_steps = (
            secret_discovery_step,
            *infisical_bootstrap_steps,
            infisical_secret_sync_step,
            secret_consumption_step,
            secret_evidence_step,
        )
        infisical_seed_steps = tuple(
            _infisical_secret_seed_steps(selected_service_profile, **selection_options(resolved_services, service_exposure))
        )
    readiness_checks = deployment_policy.readiness_checks(service_stack_contracts,
        lxc_swarm_runtime, service_exposure, EndpointReadinessCheck, InternalSwaggerReadinessCheck)
    pre_apply_steps: list[DeploymentPreApplyStep] = []
    if update_stack_name is None:
        pre_apply_steps.append(routing_evidence_step)
        pre_apply_steps.extend(_PrepareLxcStackAssets(lxc_swarm_runtime, name)
                               for name in ("traefik", "swagger")
                               if name in service_stack_by_name)
    elif update_stack_name in {"traefik", "swagger", "service-access"}:
        pre_apply_steps.append(_PrepareLxcStackAssets(lxc_swarm_runtime, update_stack_name))
    pre_apply_checks: tuple[VerifyExternalSwarmInput, ...] = ()
    if "traefik" in service_stack_by_name:
        traefik_gui_users_secret_name = _operator_config_value(
            TRAEFIK_GUI_USERS_SECRET_NAME_ENVIRONMENT,
            DEFAULT_TRAEFIK_GUI_USERS_SECRET_NAME,
        )
        traefik_gui_users_htpasswd = os.environ.get(
            TRAEFIK_GUI_USERS_HTPASSWD_ENVIRONMENT,
            "",
        ).strip()
        if traefik_gui_users_htpasswd:
            validate_traefik_htpasswd(traefik_gui_users_htpasswd)
            pre_apply_steps.insert(
                0,
                EnsureExternalSwarmSecret(
                    swarm_runtime,
                    traefik_gui_users_secret_name,
                    traefik_gui_users_htpasswd,
                    verification_target_id=_TRAEFIK_GUI_USERS_EXTERNAL_SECRET_TARGET,
                ),
            )
        pre_apply_checks = (
            VerifyExternalSwarmInput(
                swarm_runtime,
                traefik_gui_users_secret_name,
                source_ref="operator_env",
                verification_target_id=_TRAEFIK_GUI_USERS_EXTERNAL_SECRET_TARGET,
            ),
        )
    if selected_service_profile is ServiceStackProfile.SERVICE_ACCESS and update_stack_name is None and includes_service(resolved_services, "service-access"):
        pre_apply_steps.append(_PrepareLxcStackAssets(lxc_swarm_runtime, "service-access"))

    from tiny_swarm_world.infrastructure.adapters.repositories.installer_configuration_repository import InstallerConfigurationRepository

    def prepare_selected_configuration() -> None:
        InstallerConfigurationRepository.validate_environment(
            effective_environment,
            stack_names=tuple(contract.stack_name for contract in service_stack_contracts),
            deferred_keys=(("TSW_JENKINS_ADMIN_PASSWORD",)
                           if infisical_secret_sync_step is not None else ()),
        )

    return locked_services(DeploymentServices(
        workflows=DeploymentWorkflows(
            bootstrap=DeploymentApplyWorkflow(
                bootstrap_steps,
                kind=DeploymentWorkflowKind.BOOTSTRAP,
                prerequisite_checks=prerequisite_checks,
                configuration_preparation=prepare_selected_configuration,
            ),
            apply=DeploymentApplyWorkflow(
                cast(
                    tuple[DeploymentApplyStep, ...],
                    _with_infisical_post_apply_steps(
                        application_steps,
                        (
                            *infisical_apply_readiness_steps,
                            *infisical_secret_management_steps,
                            *infisical_seed_steps,
                        ),
                    ),
                ),
                pre_apply_steps=tuple(pre_apply_steps),
                pre_apply_checks=pre_apply_checks,
                prerequisite_checks=prerequisite_checks,
                configuration_preparation=prepare_selected_configuration,
                empty_selection_checks=minimal_apply_checks(
                    resolved_services, update_stack_name, service_stack_contracts, application_steps, bootstrap_steps),
            ),
            verify=DeploymentVerifyWorkflow(
                readiness_checks,
                timeout_seconds=_operator_config_float(
                    DEPLOYMENT_VERIFY_TIMEOUT_ENVIRONMENT,
                    DEFAULT_DEPLOYMENT_VERIFY_TIMEOUT_SECONDS,
                    minimum=1.0,
                ),
            ),
        )
    ), default_project_paths().repository_root, 'deployment',
       **({'profile_operation': profile_operation} if profile_operation is not None else {}))


def _uses_ingress(profile: ServiceStackProfile, update_stack: str | None, selected: tuple[str, ...] | None) -> bool:
    if update_stack is not None:
        return False
    return profile is ServiceStackProfile.SERVICE_ACCESS if selected is None else "traefik" in selected


def _build_stack_steps(
    service_stack_contracts: tuple[ServiceStackContract, ...], compose_repository: ComposeFileRepositoryYaml,
    swarm_runtime: DockerSwarmRuntime, stack_environment: dict[str, dict[str, str]],
    infisical_secret_sync_step: InfisicalSecretSyncStep | None, update_stack_name: str | None,
) -> dict[str, EnsureSwarmStack]:
    return {
        contract.stack_name: EnsureSwarmStack(
            compose_repository=compose_repository,
            swarm_runtime=swarm_runtime,
            service_stack=contract,
            stack_environment=stack_environment.get(contract.stack_name),
            credential_snapshot=(partial(infisical_secret_sync_step.resolved_snapshot,
                                         ("TSW_JENKINS_ADMIN_PASSWORD",))
                                 if update_stack_name is None and contract.stack_name == "jenkins" and infisical_secret_sync_step is not None
                                 else None),
            credential_keys=(("TSW_JENKINS_ADMIN_PASSWORD",)
                             if update_stack_name is None and contract.stack_name == "jenkins" and infisical_secret_sync_step is not None
                             else ()),
        )
        for contract in service_stack_contracts
    }


_BOUNDARY_DEFAULTS = {
    name: globals()[name]
    for name in _BOUNDARY_FUNCTION_NAMES
}
