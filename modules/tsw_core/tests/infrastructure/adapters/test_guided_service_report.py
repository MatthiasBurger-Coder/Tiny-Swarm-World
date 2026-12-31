from __future__ import annotations

import io
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from ssl import SSLCertVerificationError
from types import SimpleNamespace
from unittest.mock import Mock, call, patch

from tiny_swarm_world.application.ports.lifecycle import ManifestSnapshot
from tiny_swarm_world.application.ports.repositories.port_routing_evidence_repository import RoutingEvidenceRoute
from tiny_swarm_world.domain.ingress.desired_state import DesiredHttpsRoute, DesiredHttpsIngress
from tiny_swarm_world.infrastructure.adapters.installation import guided_report


_ProbeResult = guided_report._ProbeResult
_TlsTrust = guided_report._TlsTrust


class GuidedServiceReportTests(unittest.TestCase):
    def test_missing_response_guidance_is_specific_to_each_probe(self) -> None:
        route = Mock(service_name="demo", service_access_url="https://demo.tsw.local",
                     health_check_url="https://demo.tsw.local/health")
        with (
            patch.object(guided_report, "_probe", side_effect=[
                _ProbeResult(None, _TlsTrust.UNVERIFIED), _ProbeResult(None, _TlsTrust.PASSED),
                _ProbeResult(None, _TlsTrust.CERTIFICATE_FAILED), _ProbeResult(403, _TlsTrust.PASSED),
            ]) as probe,
            redirect_stdout(io.StringIO()) as output,
        ):
            self.assertFalse(guided_report._report_endpoint(route))
            self.assertTrue(guided_report._report_ca_https((route, route), Path("ca.crt"), Mock()))
        report = output.getvalue()
        self.assertIn("Service: Check name resolution", report)
        self.assertIn("Health check: TLS succeeded. Check the HTTP handler", report)
        self.assertIn("Selected CA probe: Check the certificate hostname", report)
        self.assertEqual(report.count("Check name resolution"), 1)
        self.assertEqual(report.count("Selected CA probe:"), 1)
        self.assertEqual(probe.call_count, 4)

    def test_shared_url_gets_one_connection_hint_per_trust_context(self) -> None:
        url = "https://demo.tsw.local"
        route = Mock(service_name="demo", service_access_url=url, health_check_url=url)
        with (
            patch.object(guided_report, "_probe", return_value=_ProbeResult(None, _TlsTrust.UNVERIFIED)) as probe,
            redirect_stdout(io.StringIO()) as output,
        ):
            self.assertFalse(guided_report._report_endpoint(route))
            self.assertFalse(guided_report._report_ca_https((route,), Path("ca.crt"), Mock()))
        self.assertEqual(output.getvalue().count("Check name resolution"), 2)
        self.assertEqual(probe.call_count, 2)

    def test_reports_observed_health_and_access_for_committed_selection_only(self) -> None:
        manifest = Mock(host="native-linux", service_preset="service-access",
                        resolved_services=("incus", "portainer", "jenkins", "pulsar"))
        manifest.effective_exposure.return_value = {}
        routes = (
            DesiredHttpsRoute("portainer", "portainer.tsw.local", "portainer", 9000,
                              health_check_url="https://portainer.tsw.local/api/status"),
            DesiredHttpsRoute("jenkins", "jenkins.tsw.local", "jenkins", 8080),
            DesiredHttpsRoute("pulsar-manager", "pulsar.tsw.local", "pulsar-manager", 80),
        )
        model = Mock(spec=DesiredHttpsIngress, routes=routes, direct_endpoints=(), skipped_routes=(),
                     diagnostic_fallback_ports=(), public_ports=(443,),
                     service_access_preferred_url_source="configured")
        store = Mock(**{"manifests.load.return_value": ManifestSnapshot(manifest, "fixture")})
        with (
            patch.object(guided_report, "build_installation_lifecycle_service", return_value=store),
            patch.object(guided_report, "ComposeFileRepositoryYaml") as repository,
            patch.object(guided_report, "load_bootstrap_inputs", return_value={}),
            patch.object(guided_report, "read_selected_public_ca", side_effect=FileNotFoundError),
            patch.object(
                guided_report, "_probe", side_effect=(
                    _ProbeResult(403, _TlsTrust.PASSED), _ProbeResult(200, _TlsTrust.PASSED),
                    _ProbeResult(204, _TlsTrust.PASSED), _ProbeResult(None, _TlsTrust.CERTIFICATE_FAILED),
                ),
            ) as probe,
            redirect_stdout(io.StringIO()) as output,
        ):
            repository.return_value.get_effective_access_model.return_value = model
            self.assertTrue(guided_report.report_service_access("service-access", {}))
        self.assertEqual(repository.call_args.kwargs["resolved_services"], manifest.resolved_services)
        self.assertFalse(repository.call_args.kwargs["write_logs"])
        self.assertEqual(probe.call_args_list, [
            call("https://jenkins.tsw.local"),
            call("https://portainer.tsw.local"),
            call("https://portainer.tsw.local/api/status"),
            call("https://pulsar.tsw.local"),
        ])
        report = output.getvalue()
        self.assertIn("incus: no published URL", report)
        self.assertIn("jenkins: health probe unverified (HTTP 403)", report)
        self.assertIn("authentication or authorization required at https://jenkins.tsw.local", report)
        self.assertIn("portainer: health probe passed (HTTP 204)", report)
        self.assertIn("verified URL https://portainer.tsw.local (HTTP 200)", report)
        self.assertIn("pulsar-manager: health probe unverified (no HTTP response)", report)
        self.assertIn("manual-host-steps.md", report)
        self.assertIn("System TLS trust for service URL: certificate verification failed.", report)
        self.assertIn("Login: unverified.", report)
        self.assertIn("Check the managed ca.crt and ca-bundle.pem", report)
        self.assertNotIn("pulsar: no published URL", report)

    def test_profile_mismatch_does_not_probe_or_print_urls(self) -> None:
        manifest = Mock(host="native-linux", service_preset="default")
        store = Mock(**{"manifests.load.return_value": ManifestSnapshot(manifest, "fixture")})
        with (
            patch.object(guided_report, "build_installation_lifecycle_service", return_value=store),
            patch.object(guided_report, "_probe") as probe,
            redirect_stdout(io.StringIO()) as output,
        ):
            self.assertFalse(guided_report.report_service_access("service-access", {}))
        probe.assert_not_called()
        self.assertIn("committed selection or access model is unavailable", output.getvalue())

    def test_probe_observes_first_response_without_following_redirects(self) -> None:
        with patch.object(guided_report, "HTTPSConnection") as factory:
            connection = factory.return_value
            response = connection.getresponse.return_value
            response.__enter__.return_value = SimpleNamespace(status=302)
            self.assertEqual(
                guided_report._probe("https://portainer.tsw.local/api/status"), _ProbeResult(302, _TlsTrust.PASSED),
            )
            connection.connect.assert_called_once_with()
            factory.assert_called_once_with("portainer.tsw.local", None, timeout=3, context=None)
            connection.request.assert_called_once_with("GET", "/api/status")
            connection.close.assert_called_once()
        self.assertEqual(guided_report._access_label(302), "redirect observed at")

    def test_connection_failure_is_unverified(self) -> None:
        with patch.object(guided_report, "HTTPSConnection") as factory:
            factory.return_value.connect.side_effect = OSError("private diagnostic")
            self.assertEqual(
                guided_report._probe("https://portainer.tsw.local"), _ProbeResult(None, _TlsTrust.UNVERIFIED),
            )
            factory.return_value.request.assert_not_called()
            factory.return_value.close.assert_called_once()

    def test_certificate_failure_is_distinct_from_missing_http_response(self) -> None:
        with patch.object(guided_report, "HTTPSConnection") as factory:
            factory.return_value.connect.side_effect = SSLCertVerificationError("private diagnostic")
            result = guided_report._probe("https://portainer.tsw.local")
        self.assertEqual(result, _ProbeResult(None, _TlsTrust.CERTIFICATE_FAILED))
        self.assertEqual(guided_report._access_label(result.status), "unverified URL")
        factory.return_value.close.assert_called_once()

    def test_tls_pass_is_kept_when_http_fails(self) -> None:
        with patch.object(guided_report, "HTTPSConnection") as factory:
            factory.return_value.getresponse.side_effect = TimeoutError
            result = guided_report._probe("https://portainer.tsw.local")
        self.assertEqual(result, _ProbeResult(None, _TlsTrust.PASSED))

    def test_strict_ingress_probe_gates_the_browser_offer(self) -> None:
        route = RoutingEvidenceRoute(
            "portainer", "portainer.tsw.local", "portainer", 9000, True,
            "https://portainer.tsw.local/health", "https://portainer.tsw.local/",
        )
        ca_path, context = Path("/fixture/ca.crt"), Mock()
        scenarios = (
            (_ProbeResult(403, _TlsTrust.PASSED), True, True),
            (_ProbeResult(403, _TlsTrust.PASSED), False, False),
            (_ProbeResult(None, _TlsTrust.CERTIFICATE_FAILED), True, False),
            (_ProbeResult(None, _TlsTrust.PASSED), True, False),
        )
        for status, offer, expected in scenarios:
            with (
                self.subTest(status=status, offer=offer),
                patch.object(guided_report, "read_selected_public_ca", return_value=(ca_path, "PEM")),
                patch.object(guided_report, "_ca_context", return_value=(context, b"DER")),
                patch.object(guided_report, "_probe", return_value=status) as probe,
                patch.object(guided_report, "offer_browser_trust") as trust,
                redirect_stdout(io.StringIO()),
            ):
                guided_report._check_ingress_ca((route,), {}, offer_browser_import=offer)
                probe.assert_called_once_with(route.service_access_url, context=context)
                if expected:
                    trust.assert_called_once_with(ca_path, b"DER")
                else:
                    trust.assert_not_called()
