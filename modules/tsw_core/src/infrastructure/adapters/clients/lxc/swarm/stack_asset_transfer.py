"""Strategy-based stack asset transfer for the LXC Swarm runtime."""

from __future__ import annotations

import hashlib
import logging
import subprocess
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Protocol

from tiny_swarm_world.application.ports.clients.port_swarm_stack_runtime import SwarmRuntimeError
from tiny_swarm_world.infrastructure.adapters.clients.lxc.swarm.stack_asset_writer import (
    asset_digest_script,
    asset_write_script,
)
from tiny_swarm_world.infrastructure.project_paths import ProjectPaths


ManagerShell = Callable[..., subprocess.CompletedProcess[str]]
DashboardRenderer = Callable[[], str]
_PUBLIC_ASSETS = frozenset({"dynamic/tls.yml", "dashboard/index.html", "swagger/openapi.json", "nginx/default.conf"})


@dataclass(frozen=True, slots=True)
class StackAssetTransferContext:
    stack_name: str
    remote_dir: str
    project_paths: ProjectPaths
    run_manager_shell: ManagerShell
    render_service_access_dashboard: DashboardRenderer

    def write_asset(self, relative_path: str, content: str) -> None:
        destination = self.remote_dir + "/" + relative_path
        try:
            self.run_manager_shell(
                asset_write_script(destination, content),
                input_text=content,
                retry_safe=True,
            )
        except SwarmRuntimeError as error:
            if (relative_path not in _PUBLIC_ASSETS or error.exit_code != 255
                    or error.failure.cause != "process_exit_failed"):
                raise
            # An ambiguous exec result is not proof of publication. Never replay the write here.
            outcome = self._observe_asset(destination, content)
            logging.getLogger("LxcSwarmRuntime.assets").warning(
                "asset_transfer exit=255 asset=%s verification=%s",
                relative_path, outcome,
            )
            if outcome != "matched":
                raise

    def _observe_asset(self, destination: str, content: str) -> str:
        try:
            result = self.run_manager_shell(asset_digest_script(destination), check=False, timeout_seconds=10)
        except (SwarmRuntimeError, OSError, subprocess.SubprocessError, UnicodeError):
            return "unavailable"
        if result.returncode != 0 or result.stderr:
            return "unavailable"
        expected = hashlib.sha256(content.encode("utf-8")).hexdigest()
        return "matched" if result.stdout == f"{expected}  -\n" else "unverified"


class StackAssetTransferStrategy(Protocol):
    def supports(self, stack_name: str) -> bool:
        pass

    def transfer(self, context: StackAssetTransferContext) -> None:
        pass


@dataclass(frozen=True, slots=True)
class TraefikAssetTransferStrategy:
    def supports(self, stack_name: str) -> bool:
        return stack_name == "traefik"

    def transfer(self, context: StackAssetTransferContext) -> None:
        tls_config = (
            context.project_paths.infra_root
            / "config"
            / "compose"
            / "traefik"
            / "dynamic"
            / "tls.yml"
        )
        context.write_asset("dynamic/tls.yml", tls_config.read_text(encoding="utf-8"))


@dataclass(frozen=True, slots=True)
class ServiceAccessAssetTransferStrategy:
    def supports(self, stack_name: str) -> bool:
        return stack_name == "service-access"

    def transfer(self, context: StackAssetTransferContext) -> None:
        context.write_asset("dashboard/index.html", context.render_service_access_dashboard())


@dataclass(frozen=True, slots=True)
class SwaggerAssetTransferStrategy:
    def supports(self, stack_name: str) -> bool:
        return stack_name == "swagger"

    def transfer(self, context: StackAssetTransferContext) -> None:
        openapi_file = (
            context.project_paths.infra_root
            / "config"
            / "compose"
            / "swagger"
            / "swagger"
            / "openapi.json"
        )
        nginx_config = (
            context.project_paths.infra_root
            / "config"
            / "compose"
            / "swagger"
            / "nginx"
            / "default.conf"
        )
        context.write_asset("swagger/openapi.json", openapi_file.read_text(encoding="utf-8"))
        context.write_asset("nginx/default.conf", nginx_config.read_text(encoding="utf-8"))


@dataclass(frozen=True, slots=True)
class StackAssetTransferRegistry:
    strategies: tuple[StackAssetTransferStrategy, ...]

    def transfer(self, context: StackAssetTransferContext) -> None:
        for strategy in self.strategies:
            if strategy.supports(context.stack_name):
                strategy.transfer(context)
                return


class StackAssetTransfer:
    """Dispatch stack-specific asset transfer through ordered strategies."""

    def __init__(
        self,
        *,
        project_paths: ProjectPaths,
        run_manager_shell: ManagerShell,
        render_service_access_dashboard: DashboardRenderer,
        strategies: Sequence[StackAssetTransferStrategy] | None = None,
    ) -> None:
        self.project_paths = project_paths
        self._run_manager_shell = run_manager_shell
        self._render_service_access_dashboard = render_service_access_dashboard
        self.registry = StackAssetTransferRegistry(
            tuple(
                strategies
                or (
                    TraefikAssetTransferStrategy(),
                    ServiceAccessAssetTransferStrategy(),
                    SwaggerAssetTransferStrategy(),
                )
            )
        )

    def transfer_stack_assets(self, stack_name: str, remote_dir: str) -> None:
        self.registry.transfer(
            StackAssetTransferContext(
                stack_name=stack_name,
                remote_dir=remote_dir,
                project_paths=self.project_paths,
                run_manager_shell=self._run_manager_shell,
                render_service_access_dashboard=self._render_service_access_dashboard,
            )
        )
