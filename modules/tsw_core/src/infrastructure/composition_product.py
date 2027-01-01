"""Product controller composition; runtime construction remains lazy for previews."""
import logging


def inspect_wsl_product_transition(root, lease):
    """Read the retained session's product evidence under the caller's installation lease."""
    from tiny_swarm_world.infrastructure.composition_lifecycle import build_installation_lifecycle_service
    from tiny_swarm_world.infrastructure.adapters.lifecycle.product_installation import PreparedProductInstallation
    from tiny_swarm_world.infrastructure.adapters.lifecycle.product_journal import JsonProductJournal
    from tiny_swarm_world.infrastructure.adapters.lifecycle.product_source import OfficialProductSource
    from tiny_swarm_world.infrastructure.adapters.lifecycle.wsl_successor import verify_session_transition
    from tiny_swarm_world.infrastructure.process.runner import SubprocessProcessRunner

    lease.require_active()
    lifecycle = build_installation_lifecycle_service(root)
    journal = JsonProductJournal(lifecycle.manifests.path.parent / 'product-upgrade.json')
    checkpoint = journal.load()
    if checkpoint is None:
        raise ValueError('Activation without a product journal.')
    installation = PreparedProductInstallation(root, lifecycle.manifests, lifecycle.catalog,
                                                OfficialProductSource(), SubprocessProcessRunner())
    verify_session_transition(installation, checkpoint, lifecycle.manifests.load())
    lease.require_active()


def build_product_upgrade(*, adoption_file=None, lifecycle=None, runtime_factory, platform_factory, deployment_factory):
    from tiny_swarm_world.application.services.product_upgrade import ProductUpgradeService
    from tiny_swarm_world.infrastructure.composition_lifecycle import build_installation_lifecycle_service, profile_runtime_factory
    from tiny_swarm_world.infrastructure.adapters.lifecycle.product_installation import PreparedProductInstallation
    from tiny_swarm_world.infrastructure.adapters.lifecycle.product_journal import JsonProductJournal
    from tiny_swarm_world.infrastructure.adapters.lifecycle.product_source import OfficialProductSource
    from tiny_swarm_world.infrastructure.adapters.lifecycle.product_runtime import ClassicProductRuntime
    from tiny_swarm_world.infrastructure.process.runner import SubprocessProcessRunner

    if lifecycle is None:
        lifecycle = build_installation_lifecycle_service()
    root = lifecycle.catalog.root
    installation = PreparedProductInstallation(root, lifecycle.manifests, lifecycle.catalog,
        OfficialProductSource(), SubprocessProcessRunner(), adoption_file=adoption_file)

    def shell_factory():
        from tiny_swarm_world.infrastructure.adapters.clients.lxc.command.manager_shell_gateway import LxcManagerShellGateway
        from tiny_swarm_world.domain.node_provider import ManagedLxcBackend

        return LxcManagerShellGateway(backend=ManagedLxcBackend.INCUS, manager_node='swarm-manager',
            timeout_seconds=30, logger=logging.getLogger('ProductUpgrade'))

    def api_factory():
        from tiny_swarm_world.infrastructure.adapters.clients.lxc.services.lxc_portainer_http_client import LxcPortainerHttpClient
        from tiny_swarm_world.domain.node_provider import ManagedLxcBackend

        return LxcPortainerHttpClient(backend=ManagedLxcBackend.INCUS, username='admin',
            password=runtime_factory._required_operator_secret_value('TSW_PORTAINER_ADMIN_PASSWORD'))._client()

    runtime = ClassicProductRuntime(root, shell_factory, api_factory, platform_factory, deployment_factory,
                                   configuration_verifier=installation.verify_bound_runtime)
    return ProductUpgradeService(lifecycle.manifests, installation,
        JsonProductJournal(lifecycle.manifests.path.parent / 'product-upgrade.json',
                           source_binder=installation.bind_configuration), runtime, operation_lock=lifecycle.operation_lock, profile_runtime_factory=profile_runtime_factory(lifecycle))


def product_successors(target):
    import os
    from tiny_swarm_world.domain.lifecycle.product_upgrade import PRODUCT_UPGRADE_TARGETS
    from tiny_swarm_world.infrastructure.adapters.lifecycle.release_policy import release_policy, reviewed_successors

    # Parsing alone cannot establish the installed platform. The installation
    # adapter checks the matching grant against inventory and runtime again.
    windows = bool(os.environ.get('TSW_WSL_MANAGEMENT_REVISION'))
    document = release_policy()
    guest = reviewed_successors(document, windows=windows)
    if windows or target in PRODUCT_UPGRADE_TARGETS or guest.execution(target):
        return guest
    native = reviewed_successors(document, native=True)
    return native if native.execution(target) or not guest.preview(target) else guest
