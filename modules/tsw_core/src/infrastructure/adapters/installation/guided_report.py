"""Report fresh access observations for the committed native installation."""

import re
import ssl
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from enum import Enum
from http.client import HTTPConnection, HTTPException, HTTPSConnection
from pathlib import Path
from urllib.parse import urlsplit

from tiny_swarm_world.application.ports.lifecycle import LifecycleStateError, ManifestSnapshot
from tiny_swarm_world.application.ports.operation_result import OperationError
from tiny_swarm_world.application.ports.repositories.port_routing_evidence_repository import RoutingEvidenceRoute
from tiny_swarm_world.application.services.deployment.write_effective_access_model_evidence import (
    build_effective_access_model_evidence,
)
from tiny_swarm_world.domain.deployment import ServiceStackProfile, service_stack_contracts_for_profile
from tiny_swarm_world.domain.ingress.desired_state import DirectServiceEndpoint
from tiny_swarm_world.domain.lifecycle.models import InstallationManifest
from tiny_swarm_world.infrastructure.adapters.ingress.local_tls_contract_resolver import (
    TlsContractConfigurationError,
    read_selected_public_ca,
)
from tiny_swarm_world.infrastructure.adapters.installation.bootstrap_configuration import (
    SimpleInstallerError,
    load_bootstrap_inputs,
)
from tiny_swarm_world.infrastructure.adapters.installation.browser_trust import BROWSER_TRUST_GUIDE, offer_browser_trust
from tiny_swarm_world.infrastructure.adapters.repositories.compose_file_repository_yaml import (
    ComposeFileRepositoryYaml,
)
from tiny_swarm_world.infrastructure.composition_lifecycle import build_installation_lifecycle_service
from tiny_swarm_world.infrastructure.project_paths import ProjectPaths, default_project_paths


class _TlsTrust(Enum):
    NOT_APPLICABLE = "not applicable"
    UNVERIFIED = "unverified"
    PASSED = "passed"
    CERTIFICATE_FAILED = "certificate verification failed"


@dataclass(frozen=True)
class _ProbeResult:
    status: int | None
    tls: _TlsTrust


def report_service_access(
    profile: str, environment: Mapping[str, str], *, offer_browser_import: bool = False,
) -> bool:
    try:
        paths = default_project_paths()
        snapshot: ManifestSnapshot = build_installation_lifecycle_service(paths.repository_root).manifests.load()
        manifest = _native_selection(snapshot, profile)
        environment = load_bootstrap_inputs(environment, paths.repository_root)
        infra_root = environment.get("TSW_INFRA_ROOT")
        if infra_root:
            paths = ProjectPaths.from_roots(paths.repository_root, paths.repository_root / infra_root)
        repository = ComposeFileRepositoryYaml(
            project_paths=paths,
            environment=environment,
            service_profile=ServiceStackProfile(profile),
            resolved_services=manifest.resolved_services,
            service_exposure=manifest.effective_exposure(),
            write_logs=False,
        )
        access_model = repository.get_effective_access_model()
        evidence = build_effective_access_model_evidence(
            access_model,
            service_profile=profile,
            generated_at=datetime.now(UTC).isoformat(),
        )
        contracts = service_stack_contracts_for_profile(
            ServiceStackProfile(profile), manifest.resolved_services, service_exposure=manifest.effective_exposure(),
        )
    except (OSError, ValueError, OperationError, SimpleInstallerError):
        print("Service access: unverified. The committed selection or access model is unavailable.", flush=True)
        return False

    print("Service access checks from this host. Browser trust and service login require separate checks.", flush=True)
    endpoints: tuple[RoutingEvidenceRoute | DirectServiceEndpoint, ...] = (
        *evidence.routes, *access_model.direct_endpoints,
    )
    published = {endpoint.service_name for endpoint in endpoints}
    published.update(contract.stack_name for contract in contracts
                     if any(endpoint.name in published for endpoint in contract.endpoints))
    for service in sorted(set(manifest.resolved_services) - published):
        print(f"{service}: no published URL in the access model; health unverified.", flush=True)
    certificate_error = False
    for endpoint in sorted(endpoints, key=lambda item: (item.service_name, item.service_access_url)):
        certificate_error |= _report_endpoint(endpoint)
    if certificate_error and evidence.routes:
        print("If the selected ingress CA passes below and system TLS fails, inspect the host trust "
              f"store. For Chrome/Chromium, see {BROWSER_TRUST_GUIDE}.", flush=True)
    if evidence.routes:
        _check_ingress_ca(evidence.routes, environment, offer_browser_import=offer_browser_import)
    return True


def _report_endpoint(endpoint: RoutingEvidenceRoute | DirectServiceEndpoint) -> bool:
    access_url, health_url = endpoint.service_access_url, endpoint.health_check_url
    if not (access_url.isprintable() and health_url.isprintable()):
        print(f"{endpoint.service_name}: invalid published URL; health unverified.", flush=True)
        return False
    access = _probe(access_url)
    health = access if health_url == access_url else _probe(health_url)
    health_label = "passed" if _successful(health.status) else "unverified"
    observed = datetime.now(UTC).isoformat(timespec="seconds")
    print(f"{endpoint.service_name}: health probe {health_label} ({_observation(health.status)}); "
          f"{_access_label(access.status)} {access_url} ({_observation(access.status)}); {observed}.", flush=True)
    print(f"  System TLS trust for service URL: {access.tls.value}. "
          f"System TLS trust for health URL: {health.tls.value}. Login: unverified.", flush=True)
    _explain_missing_response("Service", access)
    if health_url != access_url:
        _explain_missing_response("Health check", health)
    return _TlsTrust.CERTIFICATE_FAILED in (access.tls, health.tls)


def _explain_missing_response(label: str, probe: _ProbeResult) -> None:
    if probe.status is not None:
        return
    if probe.tls is _TlsTrust.CERTIFICATE_FAILED:
        advice = "Check the certificate hostname and issuing CA."
    elif probe.tls is _TlsTrust.PASSED:
        advice = "TLS succeeded. Check the HTTP handler and service readiness."
    else:
        advice = "Check name resolution, port connectivity and ingress readiness from this host."
    print(f"  {label}: {advice}", flush=True)


def _ca_context(pem: str) -> tuple[ssl.SSLContext, bytes]:
    if not re.fullmatch(r"-----BEGIN CERTIFICATE-----[\r\nA-Za-z0-9+/=]+-----END CERTIFICATE-----", pem.strip()):
        raise ValueError("Expected one public CA certificate.")
    certificate = ssl.PEM_cert_to_DER_cert(pem.strip())
    context = ssl.create_default_context(cadata=pem)
    context.verify_flags |= ssl.VERIFY_X509_STRICT
    if certificate not in context.get_ca_certs(binary_form=True):
        raise ValueError("Expected a CA certificate.")
    return context, certificate


def _check_ingress_ca(
    routes: tuple[RoutingEvidenceRoute, ...], environment: Mapping[str, str], *, offer_browser_import: bool,
) -> None:
    try:
        path, pem = read_selected_public_ca(environment)
        context, certificate = _ca_context(pem)
    except (OSError, ValueError, TlsContractConfigurationError):
        print("Ingress CA unavailable or invalid. Check the managed ca.crt and ca-bundle.pem or the "
              f"configured TSW_TRAEFIK_CA_CERT_PATH. See {BROWSER_TRUST_GUIDE}.", flush=True)
        return
    if not _report_ca_https(routes, path, context):
        print(f"Chrome trust unverified. Check the ingress and selected CA before importing. See {BROWSER_TRUST_GUIDE}.")
    elif offer_browser_import:
        offer_browser_trust(path, certificate)


def _report_ca_https(
    routes: tuple[RoutingEvidenceRoute, ...], path: Path, context: ssl.SSLContext,
) -> bool:
    print(f"Strict HTTPS with selected ingress CA {str(path)!r} (certificate and hostname checked).", flush=True)
    verified = False
    for route in routes:
        url = route.service_access_url
        if not url.isprintable() or not url.startswith("https://"):
            continue
        probe = _probe(url, context=context)
        print(f"  {url}: TLS trust {probe.tls.value}, {_observation(probe.status)}.", flush=True)
        _explain_missing_response("Selected CA probe", probe)
        verified |= probe.tls is _TlsTrust.PASSED and probe.status is not None
    return verified


def _native_selection(snapshot: ManifestSnapshot, profile: str) -> InstallationManifest:
    manifest = snapshot.manifest
    if snapshot.diagnostics or manifest is None or manifest.host != "native-linux" or manifest.service_preset != profile:
        raise LifecycleStateError("No matching committed native selection.")
    return manifest


def _probe(url: str, *, context: ssl.SSLContext | None = None) -> _ProbeResult:
    """Check TLS independently of HTTP, without proxies, redirects or credentials."""
    tls = _TlsTrust.UNVERIFIED
    try:
        target = urlsplit(url)
        if target.hostname is None:
            return _ProbeResult(None, tls)
        connection: HTTPConnection
        if target.scheme == "https":
            connection = HTTPSConnection(target.hostname, target.port, timeout=3, context=context)
        elif target.scheme == "http" and context is None:
            connection = HTTPConnection(target.hostname, target.port, timeout=3)
            tls = _TlsTrust.NOT_APPLICABLE
        else:
            return _ProbeResult(None, tls)
        try:
            if target.scheme == "https":
                connection.connect()
                tls = _TlsTrust.PASSED
            connection.request("GET", target.path or "/")
            with connection.getresponse() as response:
                return _ProbeResult(response.status, tls)
        finally:
            connection.close()
    except ssl.SSLCertVerificationError:
        return _ProbeResult(None, _TlsTrust.CERTIFICATE_FAILED)
    except (OSError, HTTPException, ValueError):
        return _ProbeResult(None, tls)


def _access_label(status: int | None) -> str:
    if _successful(status):
        return "verified URL"
    if status in (401, 403):
        return "authentication or authorization required at"
    if status is not None and 300 <= status < 400:
        return "redirect observed at"
    return "unverified URL"


def _successful(status: int | None) -> bool:
    return status is not None and 200 <= status < 300


def _observation(status: int | None) -> str:
    return f"HTTP {status}" if status is not None else "no HTTP response"
