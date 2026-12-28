"""Fixture-only WSL-12 contracts. No test invokes a real host or an external installer."""
from contextlib import redirect_stdout
from hashlib import sha256
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch
from uuid import uuid4

from modules.tsw_windows_wsl import scenario_suite as suite
from modules.tsw_windows_wsl import scenario_upgrade as upgrade
from modules.tsw_windows_wsl import scenario_windows as windows
from modules.tsw_windows_wsl.acceptance import _publish, advance
from modules.tsw_windows_wsl.acceptance_audit import SCENARIOS
from modules.tsw_windows_wsl.acceptance_windows import WindowsLab


class SuiteTests(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.root = Path(work.name)
        self.config = dict(candidate="a"*40, profile="clean", source="b"*40, user="tswoperator",
                           track="platform", campaign="f"*32,
                           management="c"*40, guide="e"*40,
                           repository="/home/tswoperator/tsw", disposable_guest=True)
        self.run = "d"*32
        self.report = dict(self.config, run=self.run, approval="approved", rows=[],
                           pending={"scenario": "preview"})

    def test_discovery_matches_controller_without_running_a_command(self):
        out = io.StringIO()
        with patch("sys.argv", ["suite", "--list"]), patch("subprocess.Popen") as popen:
            with redirect_stdout(out):
                self.assertEqual(suite.main(), 0)
            popen.assert_not_called()
        self.assertEqual(json.loads(out.getvalue())["scenarios"], list(SCENARIOS))
        self.assertEqual(set(suite.OBSERVED) | suite.DIRECT, set(SCENARIOS))

    def test_dispatch_all_actions_and_filter_observations(self):
        lab = Mock()
        lab.baseline.return_value = True
        self.assertEqual(suite.dispatch("baseline", lab), {"ready": True})
        lab.act.return_value = {"ok": True, "secret": "not for evidence"}
        for step, name in suite.ACTIONS.items():
            self.assertEqual(suite.dispatch(step, lab), {"ok": True})
            lab.act.assert_called_with(name)
        for name in suite.OBSERVED:
            lab.observe.return_value = dict.fromkeys(SCENARIOS[name], True)
            lab.observe.return_value.update(intervention=False, raw="secret")
            facts = suite.dispatch("observe-" + name, lab)
            self.assertEqual(set(facts), set(SCENARIOS[name]) | {"intervention"})
        with self.assertRaises(suite.Blocked):
            suite.dispatch("repair", lab)

    def test_wrong_profile_run_approval_or_out_of_order_step_is_rejected(self):
        for changed in ({"profile": "existing"}, {"candidate": "x"}, {"run": "e"*32},
                        {"management": "d"*40}, {"management": "a"*40, "candidate": "c"*40},
                        {"approval": "old"}, {"pending": None}):
            with self.assertRaises(suite.Blocked):
                suite.assert_context("act-conflict", self.run, dict(self.report, **changed),
                                     self.config, "approved")
        with self.assertRaises(suite.Blocked):
            suite.assert_context("act-cleanup", self.run, self.report, self.config, "approved")
        suite.assert_context("baseline", self.run, None, self.config, "approved")

    def test_resume_never_enrolls_session_after_failed_install(self):
        lab = WindowsLab(self.root, self.config, "hash")
        lab.verify = Mock()
        lab.setup = Mock(return_value=4)
        lab.adapter = Mock(return_value=(0, {}))
        self.assertEqual(lab.act("resume", self.run), 4)
        lab.adapter.assert_not_called()
        lab.setup.return_value = 0
        self.assertEqual(lab.act("resume", self.run), 0)
        lab.adapter.assert_called_once_with("Act", "session", self.run)

    @patch("modules.tsw_windows_wsl.acceptance_probes.cluster")
    @patch("modules.tsw_windows_wsl.acceptance_windows.inventory", return_value={windows.GUEST})
    def test_denied_source_observation_cannot_enter_cluster(self, inventory, cluster):
        lab = WindowsLab(self.root, self.config, "hash")
        lab.adapter = Mock(return_value=(2, {}))
        self.assertEqual(lab.observe("source_baseline", self.run, SCENARIOS["source_baseline"]), (2, {}, False))
        cluster.assert_not_called()
        lab.adapter.return_value = (0, {"identity": True})
        inventory.side_effect = [{windows.GUEST}, set()]
        self.assertEqual(lab.observe("source_baseline", self.run, SCENARIOS["source_baseline"]), (1, {}, False))
        cluster.assert_not_called()

    @patch.object(upgrade, "registration", return_value="registered")
    @patch.object(upgrade, "identity", return_value={"host": "approved"})
    @patch.object(upgrade, "inventory", return_value={windows.GUEST})
    @patch.object(windows, "inventory", return_value={windows.GUEST})
    @patch.object(windows.ScenarioLab, "guest")
    def test_source_draft_cannot_enroll_wake_or_approve_a_different_fixture(self, guest, running, *_):
        plan = self.root / "draft.json"
        fixture = {"guest": sha256(b"registered").hexdigest()}
        cfg = dict(self.config, track="upgrade", host="approved", fixture=fixture,
                   remove_disposable_guest=False, upgrades={"upgrade": {"installation": "/home/tswoperator/source"}})
        facts = {key: str(i)*64 for i, key in enumerate(("installation", "creation", "manager", "worker1", "worker2"))}
        guest.return_value = json.dumps(facts)

        def inspect(mode="draft", approval=None):
            raw = json.dumps(cfg).encode()
            plan.write_bytes(raw)
            output = io.StringIO()
            with patch.dict("os.environ", LOCALAPPDATA=str(self.root)), redirect_stdout(output):
                upgrade.inspect_source(plan, approval or sha256(raw).hexdigest(), mode, "observe")
            return json.loads(output.getvalue())

        with self.assertRaises(suite.Blocked):
            inspect(approval="0"*64)
        for change in (dict(host="wrong"), dict(fixture={"guest": "a"*64}), dict(profile="existing"),
                       dict(remove_disposable_guest=True), dict(track="platform")):
            with patch.dict(cfg, change), self.assertRaises(suite.Blocked):
                inspect()
        running.return_value = set()
        with self.assertRaises(suite.Blocked):
            inspect()
        guest.assert_not_called()
        running.return_value = {windows.GUEST}
        cfg["fixture"] = inspect()
        self.assertEqual(cfg["fixture"], dict(facts, **fixture))
        with self.assertRaises(suite.Blocked):
            inspect()
        self.assertEqual(inspect("final"), cfg["fixture"])
        guest.return_value = json.dumps(dict(facts, manager="f"*64))
        with self.assertRaises(suite.Blocked):
            inspect("final")
        guest.return_value = json.dumps(dict(facts, manager=facts["worker1"]))
        cfg["fixture"] = fixture
        with self.assertRaises(suite.Blocked):
            inspect()

    @unittest.skipIf(sys.platform == "win32", "Execute the ext4 ownership probe in the Linux guest")
    @patch("subprocess.check_output")
    def test_source_checkout_requires_clean_official_ext4_origin_and_no_upgrade(self, run):
        (self.root / ".git").mkdir(mode=0o700)
        origin = "https://github.com/MatthiasBurger-Coder/Tiny-Swarm-World.git"
        values = ["ext4", str(self.root), "source", "bb74dd6a503369f6017196bf960da9bf234a5314", origin, origin, ""]
        with patch("sys.argv", ["probe", str(self.root), "source"]):
            run.side_effect = values
            exec(upgrade._SOURCE_CHECKOUT, {})
            for index in range(len(values)):
                run.side_effect = [*values[:index], "changed"]
                with self.assertRaises(SystemExit):
                    exec(upgrade._SOURCE_CHECKOUT, {})
            for entry in ("installation/product-upgrade.json", "installation/profile-change.json", "product/active"):
                journal = self.root / ".tiny-swarm-world" / entry
                journal.parent.mkdir(parents=True, exist_ok=True)
                journal.symlink_to("missing")
                run.side_effect = values
                with self.assertRaises(SystemExit):
                    exec(upgrade._SOURCE_CHECKOUT, {})
                journal.unlink()

    @unittest.skipIf(sys.platform == "win32", "Execute the private file and UUID probe in the Linux guest")
    @patch("subprocess.check_output")
    def test_private_source_probe_checks_commitment_and_live_node_ownership(self, incus):
        state = self.root / ".tiny-swarm-world/installation"
        state.mkdir(parents=True)
        installation = str(uuid4())
        manifest = dict(host="wsl2", installation_id=installation, product=dict(revision="source"))
        nodes = {name: str(uuid4()) for name in ("swarm-manager", "swarm-worker-1", "swarm-worker-2")}
        rows = [dict(name=name, status="Running", config={"volatile.uuid": uid,
                "user.tiny_swarm_world.installation_id": installation}) for name, uid in nodes.items()]
        active = "LoadState=loaded\nActiveState=active\nMainPID=123"
        incus.side_effect = [active, json.dumps(rows), active]
        profile = dict(installation_id=installation, product_source_revision="source", controller_revision="source")
        encoded = json.dumps(manifest, sort_keys=True, separators=(",", ":")).encode()
        creation = dict(installation_committed=True, stage="completed", intent=dict(profile=profile),
                        instance_uuid=nodes.pop("swarm-manager"), worker_uuids=nodes,
                        installation_manifest_sha256=sha256(encoded).hexdigest())

        def probe():
            for name, value in (("manifest", manifest), ("profile-operation", creation)):
                path = state / (name + ".json")
                path.write_text(json.dumps(value))
                path.chmod(0o600)
            output = io.StringIO()
            with patch("sys.argv", ["probe", str(self.root), "source", "source"]), redirect_stdout(output):
                exec(upgrade._SOURCE_IDENTITY, {})
            return json.loads(output.getvalue())

        self.assertEqual(probe()["installation"], sha256(installation.encode()).hexdigest())
        listing = incus.call_args_list[1]
        self.assertEqual(listing.args[0][:4], ["/usr/bin/incus", "--force-local", "--project", "default"])
        self.assertEqual(listing.kwargs["env"]["INCUS_CONF"], "/proc/self")
        for change in (dict(stage="intent"), dict(pending_action="instance-start"),
                       dict(installation_manifest_sha256="changed"), dict(worker_uuids={"other": "invalid"})):
            with patch.dict(creation, change), self.assertRaises(SystemExit):
                probe()
        self.assertEqual(incus.call_count, 3)
        for state_text in (active.replace("active", "inactive"), active.replace("123", "0")):
            incus.side_effect = [state_text]
            with self.assertRaises(SystemExit):
                probe()
        incus.side_effect = [active, json.dumps(rows), active.replace("123", "124")]
        with self.assertRaises(SystemExit):
            probe()
        rows[0]["config"]["volatile.uuid"] = str(uuid4())
        incus.side_effect = [active, json.dumps(rows), active]
        with self.assertRaises(SystemExit):
            probe()

    @patch.object(windows, "cluster")
    @patch.object(windows, "inventory")
    def test_guest_must_stop_and_restart_independently_before_service_probes(self, inventory, cluster):
        lab = Mock()
        inventory.return_value = {windows.GUEST}
        with self.assertRaises(suite.Blocked):
            windows.ScenarioLab.stop_upgrade(lab)
        lab.put.assert_not_called()
        with self.assertRaises(suite.Blocked):
            windows.ScenarioLab.await_upgrade_restart(lab)
        inventory.return_value = set()
        lab.approval = lab.get.return_value = "approved"
        with self.assertRaises(suite.Blocked):
            windows.ScenarioLab.await_upgrade_restart(lab, timeout=0)
        lab.upgrade_session.assert_not_called()
        inventory.side_effect = [{windows.GUEST}]
        lab.upgrade_session.side_effect = suite.Blocked("different task")
        with self.assertRaises(suite.Blocked):
            windows.ScenarioLab.await_upgrade_restart(lab)
        cluster.assert_not_called()
        lab.guest.assert_not_called()
        inventory.side_effect = [{windows.GUEST}]
        lab.upgrade_session.reset_mock(side_effect=True)
        cluster.return_value = dict(nodes=True, replicas=True, networks=True)
        windows.ScenarioLab.await_upgrade_restart(lab)
        self.assertEqual(lab.upgrade_session.call_count, 2)
        lab.upgrade_session.assert_called_with("recover_upgrade", "check")

    @patch.object(windows, "read")
    @patch.object(windows, "registration")
    def test_bridge_observation_requires_the_pinned_listener_and_registration(self, registration, read):
        lab = Mock(cfg=self.config)
        lab.get.return_value = registration.return_value = str(uuid4())
        for track, key in (("platform", "candidate"), ("upgrade", "management"), ("recover_upgrade", "management")):
            lab.cfg["track"] = track
            read.return_value = "True"
            self.assertTrue(windows.ScenarioLab.bridge_running(lab))
            script = read.call_args.args[0][-1]
            self.assertIn("Test-TswStdioBridge -Distro TSW-Ubuntu", script)
            self.assertIn(self.config[key], script)
            self.assertIn(registration.return_value, script)
        read.return_value = "Running"
        self.assertFalse(windows.ScenarioLab.bridge_running(lab))
        registration.return_value = str(uuid4())
        read.reset_mock()
        with self.assertRaises(suite.Blocked):
            windows.ScenarioLab.bridge_running(lab)
        read.assert_not_called()

    @patch.object(windows, "command")
    def test_observation_uses_linked_management_task_and_live_bridge(self, command):
        lab = Mock(update=["wrapper"], cfg=dict(track="upgrade", upgrades={"upgrade": {"installation": "/source"}},
                                               fixture={"guest": "digest", "manager": "id"},
                                               source="source", candidate="target"))
        lab.guest.return_value = '{"manager":"id"}'
        lab.upgrade_session.side_effect = lambda *args: windows.ScenarioLab.upgrade_session(lab, *args)
        lab.get.return_value = {"facts": {"repeat_noop": True}}
        command.return_value.returncode = 0
        lab.bridge_running.return_value = True
        self.assertEqual(windows.ScenarioLab.observations(lab, "upgrade"),
                         dict(task=True, relay=True, repeat_noop=True, identity=True))
        command.assert_called_with(["wrapper", "-Scenario", "upgrade", "-SessionCheck", "observe"])
        lab.owners.assert_not_called()
        lab.guest.return_value = '{"manager":"changed"}'
        with self.assertRaises(suite.Blocked):
            windows.ScenarioLab.observations(lab, "source_baseline")
        self.assertEqual(lab.guest.call_args.args[-1], "source")
        lab.bridge_running.return_value = False
        with self.assertRaises(suite.Blocked):
            windows.ScenarioLab.observations(lab, "upgrade")
        command.return_value.returncode = 3
        with self.assertRaises(suite.Blocked):
            windows.ScenarioLab.observations(lab, "upgrade")

    @patch.object(windows, "ScenarioLab")
    @patch.object(suite, "approved_context")
    def test_management_rechecks_current_run_and_claims_each_phase_once(self, context, lab):
        self.config["track"] = "recover_upgrade"
        context.return_value = self.config, "approved", self.root
        args = ("plan.json", "approved", self.run, "recover_upgrade")
        result = self.root / "act-recover_upgrade.json"
        with self.assertRaises(suite.Blocked):
            suite.claim_management(*args, "preview")
        result.touch()
        with self.assertRaises(suite.Blocked):
            suite.claim_management("plan.json", "approved", self.run, "upgrade", "bind")
        with self.assertRaises(suite.Blocked):
            suite.claim_management("plan.json", "changed", *args[2:], "preview")
        with self.assertRaises(suite.Blocked):
            suite.claim_management(*args, "recover")
        for phase in ("preview", "apply", "recover", "repeat"):
            if phase != "preview":
                with self.assertRaises(suite.Blocked):
                    suite.claim_management(*args, phase)
                ready = self.root / f"act-recover_upgrade.{phase}.ready"
                ready.write_text(json.dumps("wrong"))
                with self.assertRaises(suite.Blocked):
                    suite.claim_management(*args, phase)
                ready.write_text(json.dumps("approved"))
            suite.claim_management(*args, phase)
            context.assert_called_with("act-recover_upgrade", self.run, Path("plan.json"))
            with self.assertRaises(suite.Blocked):
                suite.claim_management(*args, phase)
        lab.return_value.owned.assert_called()
        result.write_text("{}")
        with self.assertRaises(suite.Blocked):
            suite.claim_management(*args, "apply")

    @patch.object(windows, "registration", return_value="registered")
    @patch.object(windows, "command")
    def test_prepare_requires_separate_verified_management_checkout(self, command, _registration):
        self.config["management_repository"] = "/home/tswoperator/management"
        self.config["track"] = "upgrade"
        lab = Mock(cfg=self.config, update=["wrapper"])
        command.return_value.returncode = 0
        for revision in (self.config["management"], self.config["candidate"]):
            lab.guest.side_effect = [revision]
            if revision == self.config["management"]:
                self.assertTrue(windows.ScenarioLab.act(lab, "source_baseline")["ok"])
            else:
                with self.assertRaises(suite.Blocked):
                    windows.ScenarioLab.act(lab, "source_baseline")
        command.assert_called_with(["wrapper", "-Scenario", "prepare"], timeout=1800)
        lab.guest.assert_called_with("git", "-C", self.config["management_repository"], "rev-parse", "HEAD")

    def test_blocked_live_action_preserves_failure_without_replay(self):
        from modules.tsw_windows_wsl.tests.acceptance_fixture import fixture_signer
        signer = fixture_signer(self)
        self.report.update(pending=None, owner="WSL-13", scope="product-acceptance", approval="1"*64,
                           configuration="b"*64, services=["test"], versions={"test": 1}, recovery={"enabled": True})
        current = dict(host="test", session="1", boot="1")
        lab = Mock()
        lab.act.side_effect = suite.Blocked("private")
        report = self.root / "report.json"
        _publish(report, self.report, signer)
        self.assertEqual(advance(report, self.report, lab, current, signer), 2)
        self.assertEqual(self.report["rows"][0]["status"], "BLOCKED")
        self.assertNotIn("private", report.read_text())
        self.assertNotEqual(advance(report, self.report, lab, current, signer), 0)
        lab.act.assert_called_once()

    @patch.object(windows, "checked")
    def test_cleanup_rechecks_owner_before_unregister(self, checked):
        lab = Mock(cfg={"track": "platform", "remove_disposable_guest": True})
        lab.owned.side_effect = [None, suite.Blocked("replaced")]
        lab.session = ["session"]
        with self.assertRaises(suite.Blocked):
            windows.ScenarioLab.cleanup(lab)
        checked.assert_called_once_with(["session", "-Remove"])

    @patch.object(windows, "inventory", return_value={"Other"})
    @patch.object(windows, "checked")
    def test_cleanup_targets_only_named_lab_after_consent(self, checked, _inventory):
        lab = Mock(cfg={}, session=["session"])
        with self.assertRaises(suite.Blocked):
            windows.ScenarioLab.cleanup(lab)
        checked.assert_not_called()
        lab.cfg["remove_disposable_guest"] = True
        lab.cfg["track"] = "recover_upgrade"
        with self.assertRaises(suite.Blocked):
            windows.ScenarioLab.cleanup(lab)
        checked.assert_not_called()
        lab.cfg["track"] = "platform"
        self.assertTrue(windows.ScenarioLab.cleanup(lab)["ok"])
        checked.assert_called_with(["wsl.exe", "--unregister", "TSW-Ubuntu"])

    @patch("subprocess.Popen")
    def test_interruption_requires_new_checkpoint_and_failed_process(self, popen):
        process = popen.return_value.__enter__.return_value
        process.poll.side_effect = [None, None, 1]
        process.wait.return_value = 1
        stop = Mock()
        self.assertTrue(windows.interrupt_at(["fixture"], lambda: True, stop))
        stop.assert_called_once()
        process.poll.side_effect = [0, 0]
        self.assertFalse(windows.interrupt_at(["fixture"], lambda: True, stop))
        stop.assert_called_once()

    def test_diagnose_requires_real_nonempty_unchanged_results(self):
        lab = Mock(setup=["fixture"], checkpoint=self.root / "install")
        lab.checkpoint.write_bytes(b"one")
        with patch.object(windows, "read", return_value='{"AccessStatus":"skipped","Access":{}}'):
            self.assertFalse(windows.ScenarioLab.diagnose(lab)["diagnosed"])
        lab.snapshot.side_effect = [{"v": 1}, {"v": 2}]
        with patch.object(windows, "read", return_value='{"AccessStatus":"probed","Access":{"a":1},"Findings":[]}'):
            self.assertFalse(windows.ScenarioLab.diagnose(lab)["readonly"])

    @patch.object(upgrade, "command")
    def test_unsupported_update_stops_before_apply(self, command):
        command.return_value.returncode = 3
        paths = {key: "/home/tswoperator/" + key for key in
                 ("installation", "overrides", "selection", "journal", "active")}
        self.config["upgrades"] = dict(upgrade=paths, recover_upgrade={"installation": "other"})
        lab = Mock(cfg=self.config, update=["wrapper", "-Plan", "approved.json", "-Approval", "digest"])
        lab.guest.return_value = self.config["source"]
        with self.assertRaises(suite.Blocked):
            upgrade.exercise(lab, "upgrade")
        command.assert_called_once()
        self.assertNotIn("-ApplyUpdate", command.call_args.args[0])
        self.assertEqual(command.call_args.args[0], [*lab.update, "-Scenario", "upgrade"])

    @patch("modules.tsw_windows_wsl.acceptance_windows.subprocess.run")
    def test_live_command_requires_console_and_only_captures_result(self, run):
        import subprocess
        with patch.object(upgrade.sys, "stdin") as stdin, patch.object(upgrade.sys, "stderr") as stderr:
            for stdin_ok, stderr_ok in ((False, True), (True, False)):
                stdin.isatty.return_value = stdin_ok
                stderr.isatty.return_value = stderr_ok
                with self.assertRaises(suite.Blocked):
                    upgrade.invoke(["setup", "-ApplyUpdate"])
                run.assert_not_called()
            stderr.isatty.return_value = True
            run.return_value.returncode = 0
            run.return_value.stdout = b'{"status":"completed"}'
            self.assertEqual(upgrade.invoke(["setup", "-ApplyUpdate"]), '{"status":"completed"}')
            self.assertIsNone(run.call_args.kwargs["stdin"])
            self.assertIsNone(run.call_args.kwargs["stderr"])
            self.assertEqual(run.call_args.kwargs["stdout"], subprocess.PIPE)
            self.assertNotIn("--approve-live", run.call_args.args[0])

    def test_no_op_needs_final_structured_evidence_for_candidate(self):
        target = self.config["candidate"]
        result = json.dumps({"status": "no_op", "product": {"revision": target}})
        self.assertTrue(upgrade.matches_result('{"status":"preview"}\n' + result + '\nwrapper exited', target, "no_op"))
        for output in ("no_op", '{"status":"no_op"}\ncompleted', result + " junk",
                       result + '\n{"status":"failed"}', result + '\n{', result + '\n[]',
                       result.replace("status", "outcome"), result.replace(target, self.config["source"])):
            with self.subTest(output=output):
                self.assertFalse(upgrade.matches_result(output, target, "no_op"))

    @unittest.skipIf(sys.platform == "win32", "Execute the private manifest probe in the Linux guest")
    def test_manifest_markers_separate_selection_and_preserve_non_product_state(self):
        import subprocess
        import sys

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            path = root / ".tiny-swarm-world/installation/manifest.json"
            path.parent.mkdir(parents=True)
            data = dict(schema_version=2, host="wsl2", product={"revision": "old"},
                        service_preset="service-access", requested_services=["a"],
                        resolved_services=["a", "b"], selection_reasons={"b": "dependency"},
                        configuration_references=[], installation_id="original")

            def read(revision):
                path.write_text(json.dumps(data))
                path.chmod(0o600)
                return json.loads(subprocess.check_output(
                    [sys.executable, "-I", "-S", "-B", "-c", upgrade._MANIFEST_MARKERS, str(root), revision]))

            before = read("old")
            data["product"]["revision"] = "new"
            self.assertEqual(read("new"), before)
            with self.assertRaises(subprocess.CalledProcessError):
                read("old")
            data["resolved_services"].pop()
            self.assertNotEqual(read("new")["selection"], before["selection"])
            data["installation_id"] = "changed"
            self.assertNotEqual(read("new")["overrides"], before["overrides"])
            data["configuration_references"] = ["external"]
            with self.assertRaises(subprocess.CalledProcessError):
                read("new")

    @patch.object(upgrade, "invoke")
    def test_manifest_mode_checks_after_apply_and_repeat(self, invoke):
        source, target = self.config["source"], self.config["candidate"]
        for drift in (1, 2, None):
            lab = self.upgrade_fixture([], [source, target, target])
            plans = self.config["upgrades"]
            plans["upgrade"], plans["recover_upgrade"] = plans["recover_upgrade"], plans["upgrade"]
            spec = plans["upgrade"]
            spec["markers"] = "manifest-v2"
            with self.assertRaises(suite.Blocked):
                upgrade.exercise(lab, "upgrade")
            del spec["selection"], spec["overrides"]
            git = lab.guest.side_effect
            revisions = []

            def observe(*args):
                if args[0] == "git":
                    return git(*args)
                revisions.append(args[-1])
                value = "b" if len(revisions) - 1 == drift else "a"
                return json.dumps(dict(selection=value * 64, overrides="c" * 64))

            lab.guest.side_effect = observe
            invoke.side_effect = ["preview", json.dumps(dict(status="completed", product=dict(revision=target))),
                                  json.dumps(dict(status="no_op", product=dict(revision=target)))]
            if drift == 1:
                with self.assertRaises(suite.Blocked):
                    upgrade.exercise(lab, "upgrade")
                self.assertEqual(revisions, [source, target])
            else:
                self.assertEqual(upgrade.exercise(lab, "upgrade")["selection"], drift is None)
                self.assertEqual(revisions, [source, target, target])

    def upgrade_fixture(self, checkpoints, heads):
        self.enterContext(patch.object(upgrade, "require_console"))
        root = "/home/tswoperator/source"
        paths = dict(installation=root, active=root + "/.tiny-swarm-world/product/active/code",
                     journal=root + "/.tiny-swarm-world/installation/product-upgrade.json",
                     selection=root + "/selection", overrides=root + "/overrides")
        self.config["upgrades"] = dict(upgrade={"installation": "other"}, recover_upgrade=paths)
        lab = Mock(cfg=self.config, update=["wrapper"])
        observations = iter(checkpoints)
        revisions = iter(heads)

        def guest(*args):
            if args[0] == "git":
                return next(revisions)
            if args[0] == "sha256sum":
                return "c"*64
            self.assertEqual(args[-1], paths["journal"])
            return json.dumps(next(observations))

        lab.guest.side_effect = guest
        return lab

    @patch.object(upgrade, "invoke")
    def test_first_apply_requires_completed_candidate_before_repeat(self, invoke):
        source, target = self.config["source"], self.config["candidate"]
        for status, revision in (("no_op", target), ("completed", source), ("completed", target)):
            lab = self.upgrade_fixture([], [source, target, target])
            plans = self.config["upgrades"]
            plans["upgrade"], plans["recover_upgrade"] = plans["recover_upgrade"], plans["upgrade"]
            invoke.side_effect = ["preview", json.dumps({"status": status, "product": {"revision": revision}}),
                                  json.dumps({"status": "no_op", "product": {"revision": target}})]
            if status == "completed" and revision == target:
                self.assertTrue(upgrade.exercise(lab, "upgrade")["repeat_noop"])
            else:
                with self.assertRaises(suite.Blocked):
                    upgrade.exercise(lab, "upgrade")
                lab.put.assert_called_once_with("act-upgrade.apply.ready", lab.approval)

    @patch.object(upgrade, "invoke")
    @patch.object(upgrade, "interrupt_at")
    def test_recovery_requires_new_persistent_checkpoint_and_repeat_target(self, interrupt, invoke):
        source, target = self.config["source"], self.config["candidate"]
        checkpoint = ["staging", source, target, "c"*64]
        result = json.dumps({"status": "no_op", "product": {"revision": target}})

        def interrupt_after_write(argv, probe, stop):
            self.assertIn("-ApplyUpdate", argv)
            self.assertFalse(probe())
            self.assertTrue(probe())
            stop()
            return True

        interrupt.side_effect = interrupt_after_write
        for final in (target, source):
            lab = self.upgrade_fixture([None, None, checkpoint, checkpoint, checkpoint], [source, target, final])
            invoke.side_effect = ["preview", json.dumps({"status": "completed", "product": {"revision": target}}), result]
            if final == target:
                facts = upgrade.exercise(lab, "recover_upgrade")
                self.assertTrue(all(facts.values()))
            else:
                with self.assertRaises(suite.Blocked):
                    upgrade.exercise(lab, "recover_upgrade")
            lab.stop_upgrade.assert_called_once()
            self.assertIn("-RecoverUpdate", invoke.call_args_list[-2].args[0])

    @patch.object(upgrade, "invoke")
    @patch.object(upgrade, "interrupt_at")
    def test_failed_restart_does_not_read_guest_journal_or_release_recovery(self, interrupt, invoke):
        source, target = self.config["source"], self.config["candidate"]
        checkpoint = ["staged", source, target, "c"*64]
        lab = self.upgrade_fixture([None, checkpoint, checkpoint], [source])
        interrupt.side_effect = lambda argv, probe, stop: probe()
        lab.await_upgrade_restart.side_effect = suite.Blocked("no independent restart")
        with self.assertRaisesRegex(suite.Blocked, "independent restart"):
            upgrade.exercise(lab, "recover_upgrade")
        lab.put.assert_called_once_with("act-recover_upgrade.apply.ready", lab.approval)
        invoke.assert_called_once()

    @patch.object(upgrade, "invoke")
    @patch.object(upgrade, "interrupt_at")
    def test_guest_or_session_drift_during_apply_cannot_stop_guest(self, interrupt, _invoke):
        source, target = self.config["source"], self.config["candidate"]
        checkpoint = ["staged", source, target, "c"*64]
        interrupt.side_effect = lambda argv, probe, stop: probe() and stop()
        for drift in ("task", "guest", "rollback"):
            lab = self.upgrade_fixture([None, checkpoint, ["staging", *checkpoint[1:]]], [source])
            if drift == "task":
                lab.upgrade_session.side_effect = [None, suite.Blocked("task")]
            if drift == "guest":
                lab.require_running.side_effect = [None]*4 + [suite.Blocked("guest")]
            with self.assertRaises(suite.Blocked):
                upgrade.exercise(lab, "recover_upgrade")
            lab.stop_upgrade.assert_not_called()
            lab.await_upgrade_restart.assert_not_called()
            if drift == "guest":
                self.assertEqual(lab.guest.call_count, 4)

    @patch.object(upgrade, "invoke")
    @patch.object(upgrade, "interrupt_at")
    def test_recovery_rejects_stale_unrelated_or_terminal_checkpoint(self, interrupt, invoke):
        source, target = self.config["source"], self.config["candidate"]
        valid = ["admitted", source, target, "c"*64]
        interrupt.side_effect = lambda argv, probe, stop: probe()
        for checkpoints in ([valid], [None, valid, None], [None, ["staging", source, source, "c"*64]],
                            [None, ["staging", target, target, "c"*64]], [None, ["unknown", *valid[1:]]],
                            [None, ["completed", *valid[1:]]], [None, valid, ["completed", *valid[1:]]],
                            [None, valid, [*valid[:3], "d"*64]]):
            with self.subTest(checkpoints=checkpoints), self.assertRaises(suite.Blocked):
                upgrade.exercise(self.upgrade_fixture(checkpoints, [source]), "recover_upgrade")
            invoke.assert_called_once()
            invoke.reset_mock()
