"""WSL-13 controller contracts. No live side effects."""
from copy import deepcopy
import hashlib
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

from modules.tsw_windows_wsl.acceptance_probes import api_data, cluster
from modules.tsw_windows_wsl.acceptance_windows import ROOT, WindowsLab, product_root, require_reservation, site_login

from modules.tsw_windows_wsl.acceptance_evidence import artifact, payload
from modules.tsw_windows_wsl.acceptance_store import save
from modules.tsw_windows_wsl.tests.acceptance_fixture import HAS_CRYPTO, fixture_signer
from modules.tsw_windows_wsl.acceptance import _publish, advance, main, resumed, start, validate
from modules.tsw_windows_wsl.acceptance_audit import SOURCE_IDS, TRACKS, audit, passed, qualify, scenarios


class PortainerAcceptanceTests(unittest.TestCase):
    def setUp(self):
        self.api = dict(name="portainer", path="/api/users/me", header="Authorization",
                        env="TEST_API", sha256=hashlib.sha256(b"marker").hexdigest())
        self.config = dict(track="platform", profile="clean", campaign="f"*32, host="host",
                           candidate="a"*40, management="b"*40, source="c"*40, guide="d"*40,
                           portainer_auth="internal-test", candidate_directory="product",
                           sites=[dict(name="portainer", path="/", user_env="TEST_USER", password_env="TEST_PASS")],
                           apis=[self.api], routes={"portainer": 200}, services=["web"], replicas=1,
                           versions={"web": "1"}, recovery={"enabled": True})
        credentials = patch("modules.tsw_core.src.domain.configuration.internal_test_credentials."
                            "internal_test_credentials", return_value={"TSW_PORTAINER_ADMIN_PASSWORD": "fixture"})
        self.credentials = credentials.start()
        self.addCleanup(credentials.stop)

    @patch("modules.tsw_windows_wsl.acceptance_probes.api_connection")
    def test_platform_preflight_needs_no_previous_instance(self, connect):
        with patch.dict(os.environ, {}, clear=True):
            for profile in ("clean", "existing"):
                validate(dict(self.config, profile=profile), self.config)
                validate(dict(self.config, profile=profile, disposable_guest=True, resume_pre_intent=True,
                              guest_prerequisites="operator"), self.config)
            with self.assertRaises(ValueError):
                validate(dict(self.config, disposable_guest=True, resume_pre_intent=True), self.config)
            for value in (False, "true", 1, None):
                with self.assertRaises(ValueError):
                    validate(dict(self.config, disposable_guest=True, resume_pre_intent=value,
                                  guest_prerequisites="operator"), self.config)
            for change in (dict(portainer_auth=True), dict(apis=[dict(self.api, name="other")]),
                           dict(apis=[dict(self.api, header="Cookie")]), dict(apis=[self.api]*2)):
                with self.assertRaises(ValueError):
                    validate(dict(self.config, **change), self.config)
            self.credentials.return_value = {}
            with self.assertRaises(ValueError):
                validate(self.config, self.config)
        connect.assert_not_called()

    @staticmethod
    def connection(status, data):
        client = Mock()
        client.getresponse.return_value.status = status
        client.getresponse.return_value.read.return_value = data
        return client

    @patch("modules.tsw_windows_wsl.acceptance_probes.api_connection")
    def test_isolated_upgrade_reauthenticates_without_changing_marker(self, connect):
        for track in ("upgrade", "recover_upgrade"):
            config = dict(self.config, track=track, disposable_guest=True, remove_disposable_guest=False)
            for key in ("candidate_directory", "disposable_guest", "remove_disposable_guest"):
                with self.assertRaises(ValueError):
                    site_login({k: v for k, v in config.items() if k != key}, config["sites"][0])
            with patch.dict(os.environ, {"TEST_API": "stale"}, clear=True):
                for token, status, body, expected in (
                    ("one.two.three", 200, b"marker", True), ("four.five.six", 200, b"marker", True),
                    ("a.b.c", 401, b"marker", False), ("d.e.f", 200, b"changed", False),
                ):
                    marker = self.connection(status, body)
                    connect.side_effect = [self.connection(403, b""),
                                           self.connection(200, json.dumps({"jwt": token}).encode()), marker]
                    self.assertIs(api_data(config), expected)
                    marker.request.assert_called_once_with("GET", self.api["path"],
                                                           headers={"Authorization": "Bearer " + token})
                    self.assertNotIn(token, json.dumps(config))
                    self.assertEqual(os.environ["TEST_API"], "stale")

    @patch("modules.tsw_windows_wsl.acceptance_probes.api_connection")
    def test_each_observation_uses_current_login_only_after_denial(self, connect):
        with patch.dict(os.environ, TEST_API="stale"):
            for token in ("one.two.three", "four.five.six"):
                denied = self.connection(401, b"")
                login = self.connection(200, json.dumps({"jwt": token}).encode())
                marker = self.connection(200, b"marker")
                connect.side_effect = [denied, login, marker]
                self.assertTrue(api_data(self.config))
                denied.request.assert_called_once_with("GET", self.api["path"], headers={})
                self.assertEqual(login.request.call_args.args[:2], ("POST", "/api/auth"))
                marker.request.assert_called_once_with("GET", self.api["path"],
                                                       headers={"Authorization": "Bearer " + token})
                self.assertEqual(os.environ["TEST_API"], "stale")
                self.assertNotIn(token, json.dumps(self.config))
                for client in (denied, login, marker):
                    client.close.assert_called_once()

    @patch("modules.tsw_windows_wsl.acceptance_probes.api_connection")
    def test_login_refusal_and_marker_mismatch_cannot_pass(self, connect):
        connect.side_effect = [self.connection(200, b"public")]
        self.assertFalse(api_data(self.config))
        for status, body in ((302, b""), (403, b""), (200, b'{"jwt":"bad"}'), (200, b"x"*65537)):
            connect.side_effect = [self.connection(403, b""), self.connection(status, body)]
            with self.assertRaises(ValueError):
                api_data(self.config)
        connect.side_effect = [self.connection(401, b""), self.connection(200, b'{"jwt":"a.b.c"}'),
                               self.connection(200, b"changed")]
        self.assertFalse(api_data(self.config))

    @patch("modules.tsw_windows_wsl.acceptance_probes.HTTPSConnection")
    @patch("modules.tsw_windows_wsl.acceptance_probes.socket.getaddrinfo", return_value=[])
    def test_route_and_legacy_static_credentials_remain_required(self, _, client):
        with self.assertRaises(ValueError):
            api_data(self.config)
        client.assert_not_called()
        del self.config["portainer_auth"]
        with patch.dict(os.environ, {"TEST_USER": "fixture", "TEST_PASS": "fixture"}, clear=True):
            with self.assertRaises(ValueError):
                validate(self.config, self.config)
            os.environ["TEST_API"] = "fixture"
            validate(self.config, self.config)

    @patch("modules.tsw_windows_wsl.acceptance_windows.command")
    @patch("modules.tsw_windows_wsl.acceptance_windows.read")
    def test_separate_clean_checkouts_and_product_dispatch(self, read, command):
        with tempfile.TemporaryDirectory() as work:
            root = Path(work).resolve() / "management"
            product = root.parent / "product"
            root.mkdir()
            product.mkdir()
            pins = [str(root), self.config["management"], "", str(product), self.config["candidate"], ""]
            with patch("modules.tsw_windows_wsl.acceptance_windows.ROOT", root):
                read.side_effect = pins
                self.assertEqual(product_root(self.config), product)
                for track in ("upgrade", "recover_upgrade"):
                    upgrade = dict(self.config, track=track)
                    del upgrade["portainer_auth"]
                    read.side_effect = pins
                    self.assertEqual(product_root(upgrade), product)
                    read.side_effect = pins[:3]
                    with self.assertRaises(ValueError):
                        product_root(dict(upgrade, candidate_directory="../product"))
                for index in (1, 2, 4, 5):
                    changed = pins.copy()
                    changed[index] = "changed"
                    read.side_effect = changed
                    with self.assertRaises(ValueError):
                        product_root(self.config)
            lab = WindowsLab(root / "plan.json", dict(self.config, user="test", repository="/test"), "pin", product)
            lab.setup(["-Resume"])
            self.assertIn(str(product / "setup_wsl.ps1"), command.call_args.args[0])
            self.assertEqual(command.call_args.kwargs["cwd"], product)


class AcceptanceTests(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.path = Path(work.name) / "result.json"
        self.signer = fixture_signer(self)
        self.key = self.signer.public_key()
        self.report = dict(owner="WSL-13", scope="product-acceptance", profile="clean", approval="1"*64, run="1"*32, candidate="a"*40, source="b"*40,
                           track="platform", campaign="f"*32, configuration="e"*64,
                           services=["web"], versions={"test": 1}, recovery={"enabled": True},
                           management="c"*40, guide="d"*40, rows=[], pending=None)
        self.lab = Mock()
        self.lab.act.return_value = 0
        self.lab.observe.side_effect = lambda name, run, keys: (0, dict.fromkeys(keys, True), False)
        self.current = dict(host="host", boot="1", session="A")
        _publish(self.path, self.report, self.signer)

    def step(self):
        return advance(self.path, self.report, self.lab, self.current, self.signer)

    def signed(self, report):
        return dict(report, signature=self.signer.sign(payload(report)).hex())

    def test_bad_json_shapes_never_qualify(self):
        for value in (None, [], {}, True, 0, "PASS"):
            self.assertEqual(audit(value, self.key), "FAIL")
            self.assertFalse(qualify(value, key=self.key))
            self.assertFalse(passed(value, "preview"))
        self.assertFalse(qualify(key=self.key))
        missing = dict(self.report)
        del missing["rows"]
        for report in (missing, *(dict(self.report, **{k: v}) for k, v in (
                ("rows", {}), ("rows", None), ("rows", [None]), ("profile", []),
                ("track", {}), ("guide", "x"*40), ("configuration", 7), ("approval", "bad"),
                ("services", [[]]), ("run", None), ("verdict", "PASS")))):
            self.assertEqual(audit(self.signed(report), self.key), "FAIL")

    def test_even_signed_malformed_or_reordered_rows_fail(self):
        self.assertEqual(self.step(), 3)
        first, second = self.report["rows"][:2]
        for change in (dict(actual=None), dict(actual="yes"), dict(actual=[]), dict(actual={}),
                       dict(actual={"readonly": 1}), dict(exit=True), dict(exit=False), dict(exit=0.0),
                       dict(started="bad"), dict(utc="2000-01-01T00:00:00Z"), dict(run="f"*32),
                       dict(scenario="unknown"), dict(intervention=True)):
            bad = dict(first, **change)
            bad["artifact"] = artifact(bad)
            report = dict(self.report, rows=[bad], pending=None)
            self.assertEqual(audit(self.signed(report), self.key), "FAIL", change)
        for rows in ([second, first], [first, first], [first]*14, [dict(first, artifact="0"*64)]):
            report = dict(self.report, rows=rows, pending=None)
            self.assertEqual(audit(self.signed(report), self.key), "FAIL")

    def test_pending_boundary_only_allows_authenticated_continuation(self):
        from modules.tsw_windows_wsl.scenario_suite import assert_context, Blocked

        self.assertEqual(audit(self.report, self.key), "INCOMPLETE")
        self.assertEqual(self.step(), 3)
        self.assertEqual(audit(self.report, self.key), "FAIL")
        self.assertEqual(audit(self.report, self.key, checkpoint=True), "INCOMPLETE")
        args = (self.report["run"], self.report, self.report, self.report["approval"], self.key)
        assert_context("observe-logon", *args)
        with self.assertRaises(Blocked):
            assert_context("observe-reboot", *args)
        self.report["pending"]["before"]["session"] = "changed"
        with self.assertRaises(Blocked):
            assert_context("observe-logon", *args)
        self.lab.reset_mock()
        self.assertEqual(self.step(), 1)
        self.lab.act.assert_not_called()
        self.lab.observe.assert_not_called()

    @unittest.skipUnless(HAS_CRYPTO, "Requires guest python3-cryptography")
    def test_independent_ed25519_pin_and_runner_key_must_match(self):
        from cryptography.exceptions import InvalidSignature
        from cryptography.hazmat.primitives.serialization import Encoding, NoEncryption, PrivateFormat, PublicFormat
        from modules.tsw_windows_wsl.acceptance_evidence import public_key, signing_key

        keys = {
            "acceptance.key": self.signer.private_bytes(Encoding.Raw, PrivateFormat.Raw, NoEncryption()),
            "acceptance.pub": self.key.public_bytes(Encoding.Raw, PublicFormat.Raw),
        }
        with patch("modules.tsw_windows_wsl.acceptance_evidence._trusted", keys.__getitem__):
            self.assertEqual(audit(self.report, signing_key().public_key()), "INCOMPLETE")
            keys["acceptance.pub"] = fixture_signer(self).public_key().public_bytes(Encoding.Raw, PublicFormat.Raw)
            self.assertEqual(audit(self.report, public_key()), "FAIL")
            with self.assertRaises(InvalidSignature):
                signing_key()

    def test_invalid_report_and_failed_publication_preserve_both_files(self):
        before = {p: p.read_bytes() for p in self.path.parent.iterdir()}
        bad = self.signed(dict(self.report, rows=[None]))
        with self.assertRaises(ValueError):
            save(self.path, bad, self.key)
        self.assertEqual(before, {p: p.read_bytes() for p in self.path.parent.iterdir()})
        replace = Path.replace
        for target in before:
            def refuse(source, destination):
                if destination == target:
                    raise OSError("injected replacement failure")
                return replace(source, destination)
            with patch.object(Path, "replace", refuse), self.assertRaises(OSError):
                save(self.path, self.signed(dict(self.report, run="f"*32)), self.key)
            self.assertEqual(before, {p: p.read_bytes() for p in self.path.parent.iterdir()})

    def test_cli_rejects_malformed_and_duplicate_keys(self):
        from modules.tsw_windows_wsl.acceptance_evidence import read_report
        for data in (b"{", b'{"a":1,"a":2}', b"\xff"):
            self.path.write_bytes(data)
            with self.assertRaises(ValueError):
                read_report(self.path)
            with patch("sys.argv", ["acceptance", "--audit", str(self.path)]), patch("builtins.print"):
                self.assertEqual(main(), 1)

    def test_artifacts_are_write_once_and_required_for_file_audit(self):
        from modules.tsw_windows_wsl.acceptance_evidence import observation_path, read_report

        self.assertEqual(self.step(), 3)
        self.assertEqual(read_report(self.path), self.report)
        item = observation_path(self.path, self.report["rows"][0])
        item.write_bytes(b"changed")
        with self.assertRaises(ValueError):
            read_report(self.path)
        with self.assertRaises(ValueError):
            save(self.path, self.report, self.key)
        self.assertEqual(item.read_bytes(), b"changed")
        item.unlink()
        with self.assertRaises(FileNotFoundError):
            read_report(self.path)

    def test_resume_never_replays_installation(self):
        self.assertEqual(self.step(), 3)
        self.assertEqual(self.step(), 2)
        self.report = json.loads(self.path.read_bytes())
        self.current["session"] = "B"
        self.assertEqual(self.step(), 3)
        self.report = json.loads(self.path.read_bytes())
        self.current.update(session="C", boot="2")
        self.assertEqual(self.step(), 0)
        self.assertEqual([call.args[0] for call in self.lab.act.call_args_list], list(scenarios("platform")))
        other = dict(self.report, profile="existing", approval="second", run="two")
        self.assertFalse(qualify(self.report, other, key=self.key))
        self.assertIn(other["management"], self.path.with_suffix(".md").read_text(encoding="utf-8"))
        self.assertFalse(qualify(self.report, dict(other, management="e"*40), key=self.key))
        for revision in (None, other["source"], other["candidate"], "short"):
            self.assertEqual(audit(dict(other, management=revision), self.key), "FAIL")
        legacy = other.copy()
        del legacy["management"]
        self.assertEqual(audit(legacy, self.key), "FAIL")
        self.assertFalse(qualify(self.report, dict(other, candidate="different"), key=self.key))
        self.report["rows"][0]["kind"] = "fixture"
        self.assertEqual(audit(self.report, self.key), "FAIL")

    def test_four_required_runs_or_full_legacy_campaign_qualify(self):
        reports = []
        for profile in ("clean", "existing"):
            for track in TRACKS:
                n = len(reports) + 1
                fixture = None if track == "platform" else {
                    key: f"{10*n+i:064x}" for i, key in enumerate(SOURCE_IDS)}
                report = dict(self.report, run=f"{n:032x}", approval=f"{n:064x}", rows=[],
                              profile=profile, track=track, fixture=fixture)
                _publish(self.path, report, self.signer)
                self.lab.reset_mock()
                for i in range(3):
                    code = advance(self.path, report, self.lab, dict(host="test", session=str(i), boot=str(i//2)), self.signer)
                    if code != 3:
                        break
                self.assertEqual(code, 0)
                calls = [call.args[0] for call in self.lab.act.call_args_list]
                self.assertEqual(calls, list(scenarios(track)))
                if fixture:
                    self.assertEqual(calls, ["source_baseline", track])
                reports.append(report)
        self.assertTrue(qualify(*reversed(reports), key=self.key))
        required = [reports[0], *reports[3:]]
        required[-1] = dict(required[-1], management="e"*40)
        _publish(self.path, required[-1], self.signer)
        self.assertTrue(qualify(*reversed(required), key=self.key))
        self.assertFalse(qualify(*required))
        unsigned = deepcopy(required)
        for item in unsigned:
            del item["signature"]
        self.assertFalse(qualify(*unsigned, key=self.key))
        for field in ("run", "approval", "campaign", "configuration"):
            changed = deepcopy(required)
            changed[-1][field] = required[0][field] if field in ("run", "approval") else "0"*len(required[0][field])
            self.assertEqual(audit(changed[-1], self.key), "FAIL")
            for row in changed[-1]["rows"]:
                row["run"] = changed[-1]["run"]
                row["artifact"] = artifact(row)
            changed[-1] = self.signed(changed[-1])
            self.assertEqual(audit(changed[-1], self.key), "PASS")
            self.assertFalse(qualify(*changed, key=self.key))
        pin = patch("modules.tsw_windows_wsl.acceptance.public_key", return_value=self.key)
        pin.start()
        self.addCleanup(pin.stop)
        paths = []
        for report in required:
            path = self.path.with_name(report["run"] + ".json")
            path.write_text(json.dumps(report), encoding="utf-8")
            paths.append(str(path))
        with patch("sys.argv", ["acceptance", "--audit", *paths]), patch("builtins.print"):
            self.assertEqual(main(), 0)
        with patch("sys.argv", ["acceptance", "--audit", *paths[:-1]]), patch("builtins.print"):
            self.assertEqual(main(), 1)
        self.assertFalse(qualify(*required, required[0], key=self.key))
        for i in range(len(required)):
            self.assertFalse(qualify(*required[:i], *required[i+1:], key=self.key))
        for change in (dict(candidate="e"*40), dict(guide="e"*40), dict(source="e"*40),
                       dict(management="a"*40), dict(management=""), dict(campaign="e"*32),
                       dict(fixture=required[2]["fixture"]), dict(configuration="b"*64),
                       dict(profile="clean"), dict(track="upgrade"), dict(pending={"scenario": "recover_upgrade"})):
            self.assertFalse(qualify(*required[:-1], self.signed(dict(required[-1], **change)), key=self.key))
        self.assertFalse(qualify(*reports[:-1], key=self.key))
        for change in (dict(profile="clean"), dict(track="upgrade"), dict(run=reports[2]["run"]),
                       dict(approval=reports[1]["approval"]), dict(services=["other"]), dict(campaign="e"*32),
                       dict(configuration="a"*64), dict(rows=reports[-1]["rows"][1:])):
            self.assertFalse(qualify(*reports[:-1], self.signed(dict(reports[-1], **change)), key=self.key))
        for key in SOURCE_IDS:
            reused = dict(reports[-1]["fixture"], **{key: reports[1]["fixture"][key]})
            self.assertFalse(qualify(*reports[:-1], self.signed(dict(reports[-1], fixture=reused)), key=self.key))
        reports[-1]["rows"][0]["actual"]["data"] = False
        self.assertFalse(qualify(*reports, key=self.key))

    @patch("modules.tsw_windows_wsl.acceptance.inventory")
    def test_retained_guest_requires_running_registration_and_right_profile(self, inventory):
        cfg = dict(self.report, track="upgrade")
        for installed, running in ((set(), set()), ({"TSW-Ubuntu"}, set()),
                                   ({"TSW-Ubuntu", "Other"}, {"TSW-Ubuntu"})):
            inventory.side_effect = [installed, running]
            with self.assertRaises(ValueError):
                start(cfg, "approval", self.lab)
        self.lab.adapter.assert_not_called()

    def test_failed_or_repaired_observations_stop_execution(self):
        for facts, repaired in [({}, False), ({"readonly": "true"}, False),
                                ({"readonly": True}, True)]:
            self.report["rows"] = []
            _publish(self.path, self.report, self.signer)
            self.lab.observe.side_effect = None
            self.lab.observe.return_value = (0, facts, repaired)
            self.assertEqual(self.step(), 1)
            self.assertEqual(audit(self.report, self.key), "FAIL")
            self.assertEqual(self.step(), 1)
            self.assertEqual(len(self.report["rows"]), 1)

    def test_exception_message_never_reaches_disk(self):
        self.lab.act.side_effect = RuntimeError("sensitive-example")
        self.assertEqual(self.step(), 2)
        self.assertNotIn("sensitive-example", self.path.read_text())
        self.assertEqual(self.report["rows"][0]["status"], "BLOCKED")
        self.assertRegex(self.path.with_suffix(".diagnostic").read_text(),
                         r"^action RuntimeError controller operation=controller elapsed_ms=\d+\n$")

    def test_existing_diagnostic_does_not_change_blocked_verdict(self):
        diagnostic = self.path.with_suffix(".diagnostic")
        diagnostic.write_text("original")
        self.lab.observe.side_effect = TimeoutError("sensitive-example")
        self.assertEqual(self.step(), 2)
        self.assertEqual(diagnostic.read_text(), "original")
        self.assertEqual(audit(self.report, self.key), "FAIL")

    def test_observation_diagnostic_records_only_location_and_category(self):
        self.lab.observe.side_effect = lambda *_: cluster({"user": "test"})
        with patch("modules.tsw_windows_wsl.acceptance_probes.docker", side_effect=TimeoutError("secret")):
            self.assertEqual(self.step(), 2)
        self.assertRegex(self.path.with_suffix(".diagnostic").read_text(),
                         r"^observation TimeoutError acceptance_probes [0-9]+ operation=cluster elapsed_ms=\d+\n$")

    def test_failed_probe_retains_operation_and_exit_only(self):
        self.lab.observe.side_effect = lambda *_: cluster({"user": "private"})
        with patch("modules.tsw_windows_wsl.acceptance_windows.command",
                   return_value=Mock(returncode=255, stderr=b"private")):
            self.assertEqual(self.step(), 2)
        self.assertRegex(self.path.with_suffix(".diagnostic").read_text(),
                         r"^observation probe nodes 255 acceptance_windows [0-9]+ operation=cluster elapsed_ms=\d+\n$")

    def test_upgrade_probe_exception_preserves_signed_failure_and_excludes_private_output(self):
        from modules.tsw_windows_wsl.acceptance_probes import docker

        self.report.update(track="upgrade", profile="existing",
                           fixture={k: hashlib.sha256(k.encode()).hexdigest() for k in SOURCE_IDS})
        _publish(self.path, self.report, self.signer)

        def observe(name, run, keys):
            if name == "source_baseline":
                return 0, dict.fromkeys(keys, True), False
            return docker("private-user", "inspect", "--type", "task", "private-task")

        self.lab.observe.side_effect = observe
        with patch("modules.tsw_windows_wsl.acceptance_windows.command",
                   return_value=Mock(returncode=255, stderr=b"private-error")):
            self.assertEqual(self.step(), 2)
        self.assertEqual(audit(self.report, self.key), "FAIL")
        self.assertEqual([row["status"] for row in self.report["rows"]], ["PASS", "BLOCKED"])
        self.assertRegex(self.path.with_suffix(".diagnostic").read_text(),
                         r"^observation probe task-details 255 acceptance_windows \d+ operation=controller elapsed_ms=\d+\n$")
        self.assertNotIn("private-", self.path.read_text())

    def test_reboot_needs_new_session_same_host_and_different_boot(self):
        pending = dict(scenario="reboot", before=self.current)
        for changes in (dict(session="B"), dict(boot="2"), dict(host="other", boot="2", session="B")):
            self.assertFalse(resumed(pending, dict(self.current, **changes)))

    @patch("modules.tsw_windows_wsl.acceptance_probes.docker")
    def test_running_task_without_network_fails(self, docker):
        docker.side_effect = ["Ready Active\n" * 3, "web 1/1", "a"*25 + " web", "b"*25,
                              json.dumps([dict(ID="b"*25, ServiceID="a"*25, Status=dict(State="running"),
                                               NetworksAttachments=[])])]
        result = cluster(dict(user="test", replicas=1, services=["web"]))
        self.assertTrue(result["nodes"])
        self.assertTrue(result["replicas"])
        self.assertFalse(result["networks"])

    def bootstrap_cluster(self, tasks, ratio="0/1", name="pulsar_pulsar-manager-bootstrap"):
        services = [f"service{i}" for i in range(18)]
        counts = [3] + [1] * 17
        rows = [f"{service} {n}/{n}" for service, n in zip(services, counts)]
        responses = ["Ready Active\n" * 3, "\n".join([*rows, f"{name} {ratio}"])]
        running = [dict(ID=f"{i:023d}{slot:02d}", ServiceID=f"{i:025d}",
                        Status=dict(State="running"), NetworksAttachments=[{}])
                   for i, n in enumerate(counts) for slot in range(n)]
        responses.extend(["\n".join(t["ID"] for t in tasks), json.dumps(tasks)])
        responses.append("\n".join(f"{i:025d} {n}" for i, n in enumerate(services)))
        responses.extend(["\n".join(t["ID"] for t in running), json.dumps(running)])
        with patch("modules.tsw_windows_wsl.acceptance_probes.docker", side_effect=responses) as probe:
            facts = cluster(dict(user="test", replicas=20, services=[*services, name]))
            self.assertEqual(probe.call_count, 7)
            return facts

    def test_batch_checks_each_task_identity_and_service_count(self):
        service, task = "a"*25, "b"*25
        for bad_id, owner in (("c"*25, service), (task, "d"*25)):
            responses = ["Ready Active\n"*3, "web 1/1", service + " web", task,
                         json.dumps([dict(ID=bad_id, ServiceID=owner)])]
            with patch("modules.tsw_windows_wsl.acceptance_probes.docker", side_effect=responses):
                with self.assertRaisesRegex(ValueError, "ownership"):
                    cluster(dict(user="test", replicas=1, services=["web"]))

    def test_ac08_completed_bootstrap_with_18_running_services(self):
        success = dict(ID="b", Slot=1, DesiredState="shutdown", CreatedAt="2026-01-01T00:00:00.1Z",
                       Status=dict(State="complete", ContainerStatus=dict(ExitCode=0)))
        failed = dict(success, ID="a", CreatedAt="2026-01-01T00:00:00Z",
                      Status=dict(State="failed", ContainerStatus=dict(ExitCode=1)))
        for history in ([success], [failed, success], [success, failed]):
            self.assertTrue(all(self.bootstrap_cluster(history).values()))
        for history in ([], [failed], [success, dict(failed, CreatedAt="2026-01-02T00:00:00Z")],
                        [success, dict(failed, CreatedAt=success["CreatedAt"])],
                        [success, dict(failed, DesiredState="running")],
                        [dict(success, Status=dict(State="running", ContainerStatus=dict(ExitCode=0)))],
                        [dict(success, Status=dict(State="complete"))]):
            with self.subTest(history=history), self.assertRaises(ValueError):
                self.bootstrap_cluster(history)
        for code in (1, False, "0"):
            with self.subTest(code=code), self.assertRaises(ValueError):
                self.bootstrap_cluster([dict(success, Status=dict(State="complete",
                                                                  ContainerStatus=dict(ExitCode=code)))])
        with self.assertRaises(ValueError):
            self.bootstrap_cluster([success], ratio="1/1")
        with self.assertRaises(ValueError):
            self.bootstrap_cluster([success], name="other_pulsar-manager-bootstrap")

    @patch("modules.tsw_windows_wsl.acceptance_probes.request")
    def test_public_page_is_not_authenticated_evidence(self, request):
        request.return_value = (200, b"")
        self.assertFalse(api_data({"apis": [{}]}))
        request.assert_called_once_with({}, False)

    @patch("modules.tsw_windows_wsl.acceptance_windows.read")
    def test_only_reserved_plan_can_enter_live_mode(self, read):
        launcher = ROOT / "modules/tsw_windows_wsl/resume_acceptance.ps1"
        read.return_value = f'-NoProfile -File "{launcher}" -Plan "lab.json" -Approval approved -ContinueOnly'
        require_reservation("lab.json", "approved")
        with self.assertRaises(ValueError):
            require_reservation("other.json", "approved")
        with self.assertRaises(ValueError):
            require_reservation("lab.json", "changed")
        read.return_value = 'pwsh -Plan "lab.json" -Approval approved -ContinueOnly'
        with self.assertRaises(ValueError):
            require_reservation("lab.json", "approved")
