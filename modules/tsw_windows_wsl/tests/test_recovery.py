import unittest
from pathlib import Path
from types import SimpleNamespace as Record
from unittest.mock import AsyncMock, Mock, patch

from modules.tsw_windows_wsl import recovery, session_nodes


class ColdStartTests(unittest.IsolatedAsyncioTestCase):
    unit = ("LoadState=loaded\nUnitFileState=enabled\nFragmentPath=/etc/systemd/system/tsw566-n26-nodes.service\n"
            "DropInPaths=\nResult=success\nActiveState=active\nSubState=exited\nJob=\n")

    async def test_wait_for_queued_and_activating_unit_without_starting_nodes(self):
        queued = self.unit.replace("=active", "=inactive").replace("exited", "dead").replace("Job=", "Job=9")
        starting = self.unit.replace("=active", "=activating").replace("exited", "start")
        with patch.object(session_nodes.subprocess, "check_output", side_effect=[queued, starting, self.unit]) as show, \
                patch.object(session_nodes.asyncio, "sleep", new_callable=AsyncMock) as sleep:
            await session_nodes.await_node_unit()
        self.assertEqual(sleep.await_count, 2)
        for call in show.call_args_list:
            self.assertEqual(call.args[0][:3], ["/usr/bin/systemctl", "show", "tsw566-n26-nodes.service"])

    def test_refuse_failed_replaced_or_disabled_node_unit(self):
        for output in (self.unit.replace("=active", "=failed"), self.unit.replace("success", "timeout"),
                       self.unit.replace("enabled", "disabled"), self.unit.replace("DropInPaths=", "DropInPaths=/tmp/x"),
                       self.unit.replace("/etc/", "/run/")):
            with patch.object(session_nodes.subprocess, "check_output", return_value=output), self.assertRaises(ValueError):
                session_nodes.node_unit_ready()

    def test_absence_only_allowed_before_first_unit_enrollment(self):
        absent = "LoadState=not-found\nActiveState=inactive\nSubState=dead"
        with patch.object(session_nodes.subprocess, "check_output", return_value=absent), \
                patch.object(session_nodes.os.path, "lexists", side_effect=[False, True]):
            self.assertTrue(session_nodes.node_unit_ready())
            with self.assertRaises(ValueError):
                session_nodes.node_unit_ready()


class RecoveryTests(unittest.TestCase):
    def setUp(self):
        self.journal = self.enterContext(patch.object(recovery, "JsonProfileLifecycleJournal")).return_value
        self.manifests = self.enterContext(patch.object(recovery, "JsonManifestRepository")).return_value
        self.enterContext(patch.object(recovery, "JsonProfileChangeJournal")).return_value.load.return_value = None
        self.candidate = self.enterContext(patch.object(recovery, "require_commit_candidate"))
        self.enterContext(patch.object(recovery, "installation_manifest_sha256", return_value="digest"))
        self.checkpoint = self.journal.load.return_value
        self.checkpoint.intent.profile.controller_revision = "pin"
        self.checkpoint.installation_manifest_sha256 = "digest"
        self.checkpoint.installation_committed = True

    def tearDown(self):
        self.journal.save.assert_not_called()
        self.manifests.save.assert_not_called()

    def test_manifest_boundary_and_stale_wrapper(self):
        self.assertEqual(recovery.inspect_creation(Path.cwd(), "pin")[0], "committed")
        self.candidate.assert_called_once()
        self.checkpoint.installation_committed = False
        self.assertEqual(recovery.inspect_creation(Path.cwd(), "pin")[0], "complete-marker")
        self.manifests.load.return_value.manifest = None
        self.assertEqual(recovery.inspect_creation(Path.cwd(), "pin")[0], "recover")
        self.checkpoint.installation_committed = True
        with self.assertRaises(ValueError):
            recovery.inspect_creation(Path.cwd(), "pin")

    def test_revision_corruption_and_digest_drift_block(self):
        with self.assertRaises(ValueError):
            recovery.inspect_creation(Path.cwd(), "other")
        self.checkpoint.installation_manifest_sha256 = "changed"
        with self.assertRaises(ValueError):
            recovery.inspect_creation(Path.cwd(), "pin")
        self.journal.load.side_effect = ValueError("invalid")
        with self.assertRaises(ValueError):
            recovery.inspect_creation(Path.cwd(), "pin")


class SessionTests(unittest.IsolatedAsyncioTestCase):
    async def test_only_exact_stopped_nodes_start_once(self):
        service = Mock(runtime=AsyncMock())
        checkpoint = Record(intent=Record(node_name="manager", workers=[Record(node_name="worker")]),
                            worker_uuids={"worker": "w"}, instance_uuid="m")

        def observation(manager, worker, uuid="w"):
            return Record(instance_state=manager, instance_uuid="m", profile_state="exact",
                          effective_routes_match=True, listeners_clear=True, listeners_match=True,
                          workers=[Record(node_name="worker", instance_uuid=uuid, state=worker, no_proxy=True)])

        stopped = observation("stopped", "stopped")
        partial = observation("running", "stopped")
        ready = observation("running", "running")
        with patch("tiny_swarm_world.application.services.installation_profile.observe") as observe:
            observe.side_effect = [observation("stopped", "stopped", "foreign")]
            with self.assertRaises(ValueError):
                await session_nodes.start_nodes(service, checkpoint, None)
            service.runtime.start_instance.assert_not_awaited()
            observe.side_effect = [stopped, stopped, partial, partial, ready, ready]
            for _ in range(2):
                await session_nodes.start_nodes(service, checkpoint, None)
            service.runtime.start_instance.assert_awaited_once_with(checkpoint.intent)
            service.runtime.start_worker.assert_awaited_once_with(checkpoint.intent, "worker")

class PersistedRecoveryTests(unittest.TestCase):
    def test_interruption_after_linux_commit_preserves_both_files(self):
        from tempfile import TemporaryDirectory
        from modules.tsw_core.tests.domain.lifecycle.test_models import manifest_fixture
        from modules.tsw_core.tests.domain.lifecycle.test_profile_lifecycle import intent_fixture
        from modules.tsw_windows_wsl import stages
        from tiny_swarm_world.domain.lifecycle.models import migrate_manifest_v1
        from tiny_swarm_world.domain.lifecycle.profile_lifecycle import ProfileLifecycleCheckpoint

        root = Path(self.enterContext(TemporaryDirectory()))
        intent = intent_fixture()
        manifest = migrate_manifest_v1(manifest_fixture()).model_copy(update={
            "installation_id": intent.profile.installation_id,
            "installation_profile": intent.profile.profile,
            "checkpoint_reference": "profile-" + intent.profile.operation_id,
        })
        checkpoint = ProfileLifecycleCheckpoint(
            intent=intent, stage="completed", previous_stage="completed",
            instance_uuid="11111111-1111-1111-1111-111111111111", installation_committed=True,
            installation_manifest_sha256=recovery.installation_manifest_sha256(manifest),
            observation_sha256="a" * 64,
        )
        journal = recovery.JsonProfileLifecycleJournal(root)
        repository = recovery.JsonManifestRepository(journal.path.with_name("manifest.json"))
        with recovery.JsonInstallationOperationLock(root).exclusive("profile-lifecycle") as lease:
            with journal.exclusive(lease):
                journal.save(checkpoint, expected=None, lease=lease)
            repository.save(manifest, expected_token=None)
        before = (journal.path.read_bytes(), repository.path.read_bytes())
        with patch.object(Path, "cwd", return_value=root), patch.object(stages, "run") as run:
            self.assertTrue(stages.reconcile("Resume", intent.profile.controller_revision))
            run.assert_not_called()
        self.assertEqual(before, (journal.path.read_bytes(), repository.path.read_bytes()))


class SessionObservationTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        import os
        from modules.tsw_windows_wsl.session_observer import SessionObservationRunner
        from tiny_swarm_world.infrastructure.adapters.network_preparation.trusted_process import PROBE
        self.enterContext(patch.dict(os.environ, WSL_DISTRO_NAME="Guest"))
        self.delegate = AsyncMock()
        self.runner = SessionObservationRunner(self.delegate, "Guest")
        self.prefix = ("/mnt/c/Windows/System32/wsl.exe", "--distribution", "Guest", "--user", "root",
                       "--cd", "/", "--exec", "/usr/bin/env", "-i", "LC_ALL=C",
                       "PATH=/usr/sbin:/usr/bin:/sbin:/bin")
        self.sudo = ("/usr/bin/sudo", "-n", "--")
        self.proof = (*self.sudo, "/usr/bin/python3", "-I", "-B", "-c", PROBE)
        self.ss = ("/usr/bin/ss", "-H", "-O", "-ltnp")

    async def test_real_listener_parser_with_cold_cache_and_denied_interop(self):
        from tiny_swarm_world.application.ports.lifecycle import LifecycleStateError
        from tiny_swarm_world.infrastructure.adapters.clients.lxc.command.node_command import LxcNodeCommandResult
        from tiny_swarm_world.infrastructure.adapters.clients.lxc.profile.lifecycle import IncusProfileLifecycleRuntime
        from tiny_swarm_world.infrastructure.adapters.clients.lxc.profile.observations import read_listeners

        intent = Record(catalog_ports=(443,))
        self.delegate.run.return_value = LxcNodeCommandResult(1, stderr="password is required")
        with self.assertRaises(LifecycleStateError):
            await read_listeners(IncusProfileLifecycleRuntime(self.delegate), intent)
        self.delegate.run.assert_awaited_once_with((*self.sudo, *self.ss), 30)
        self.delegate.reset_mock()
        runtime = IncusProfileLifecycleRuntime(self.runner)
        with self.assertRaises(LifecycleStateError):
            await read_listeners(runtime, intent)
        self.delegate.run.assert_awaited_once_with((*self.prefix, *self.ss), 30)
        self.delegate.run.return_value = LxcNodeCommandResult(0, stdout="LISTEN 0 8 127.0.0.1:443 *:* pid=42\n")
        self.assertEqual(await read_listeners(runtime, intent), [("127.0.0.1", 443, 42)])

    async def test_only_exact_proof_is_privileged_and_effects_are_unchanged(self):
        pids = ("23", "45", "67")
        await self.runner.run((*self.proof, *pids), 7)
        self.delegate.run.assert_awaited_once_with(
            (*self.prefix, "/usr/bin/python3", "-I", "-S", "-B", "-c", self.proof[-1], *pids), 7)
        effect = ("/usr/bin/incus", "start", "swarm-manager")
        await self.runner.run(effect, 9)
        self.delegate.run.assert_awaited_with(effect, 9)

    async def test_rejects_argument_drift_or_changed_distribution_before_launch(self):
        import os
        from modules.tsw_windows_wsl.session_observer import SessionObservationRunner
        for invalid in ((*self.sudo, *self.ss, "--extra"), (*self.sudo, "/bin/sh"),
                        (*self.proof[:-1], "pass", "1", "2", "3"), (*self.proof, "0", "2", "3"),
                        (*self.proof, "1", "2", "4194304"), (*self.proof, "1", "2", "3;id")):
            with self.assertRaises(ValueError):
                await self.runner.run(invalid, 10)
        with patch("modules.tsw_windows_wsl.session_observer._PROBE_DIGEST", "bad"), self.assertRaises(ValueError):
            await self.runner.run((*self.proof, "1", "2", "3"), 10)
        with self.assertRaises(ValueError):
            SessionObservationRunner(self.delegate, "--default")
        os.environ["WSL_DISTRO_NAME"] = "Other"
        with self.assertRaises(ValueError):
            await self.runner.run((*self.sudo, *self.ss), 10)
        self.delegate.run.assert_not_awaited()


class RetainedSessionTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        from tempfile import TemporaryDirectory
        from modules.tsw_core.tests.domain.lifecycle.test_models import manifest_fixture
        from modules.tsw_core.tests.domain.lifecycle.test_profile_lifecycle import intent_fixture
        from modules.tsw_windows_wsl import session_link
        from tiny_swarm_world.domain.lifecycle.models import migrate_manifest_v1
        from tiny_swarm_world.domain.lifecycle.profile_lifecycle import ProfileLifecycleCheckpoint

        self.link = session_link
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.helper = Path(self.enterContext(TemporaryDirectory()))
        self.legacy = session_link.LEGACY_REVISION
        intent = intent_fixture()
        profile = intent.profile.model_copy(update={
            "controller_revision": self.legacy, "product_source_revision": self.legacy,
        })
        intent = intent.model_copy(update={"profile": profile})
        base = migrate_manifest_v1(manifest_fixture())
        manifest = base.model_copy(update={
            "installation_id": profile.installation_id,
            "installation_profile": profile.profile,
            "checkpoint_reference": "profile-" + profile.operation_id,
            "product": base.product.model_copy(update={"revision": self.legacy}),
        })
        self.checkpoint = ProfileLifecycleCheckpoint(
            intent=intent, stage="completed", previous_stage="completed",
            instance_uuid="11111111-1111-1111-1111-111111111111", installation_committed=True,
            installation_manifest_sha256=recovery.installation_manifest_sha256(manifest),
            observation_sha256="a" * 64,
        )
        self.journal = recovery.JsonProfileLifecycleJournal(self.root)
        self.repository = recovery.JsonManifestRepository(self.journal.path.with_name("manifest.json"))
        self.lock = recovery.JsonInstallationOperationLock(self.root)
        with self.lock.exclusive("profile-lifecycle") as lease:
            with self.journal.exclusive(lease):
                self.journal.save(self.checkpoint, expected=None, lease=lease)
            self.repository.save(manifest, expected_token=None)

    async def test_distinct_helper_uses_original_lease_without_setup_or_journal_writes(self):
        from modules.tsw_core.tests.domain.lifecycle.test_profile_lifecycle import admitted_fixture
        before = (self.journal.path.read_bytes(), self.repository.path.read_bytes())
        with self.lock.exclusive("platform") as lease:
            with self.assertRaises(ValueError):
                recovery.inspect_creation(self.root, "b" * 40)
            _, digest = self.link.linked_creation(self.root, lease)
        with (
            patch.object(Path, "cwd", return_value=self.helper),
            patch.object(self.link.stages, "qualify"),
            patch.object(self.link.workspace, "verify_packages"),
            patch.object(self.link, "qualify_installation") as check,
            patch("tiny_swarm_world.application.services.installation_profile.admitted_matrix",
                  return_value=admitted_fixture()),
            patch.object(session_nodes, "start_nodes") as start,
        ):
            await session_nodes.main("b" * 40, "Guest", str(self.root), digest)
            check.assert_called_once_with(self.root, "Guest")
            service, checkpoint, _ = start.await_args.args
            self.assertEqual(service.journal.path, self.journal.path)
            self.assertEqual(checkpoint.intent.profile.controller_revision, self.legacy)
            with self.assertRaises(ValueError):
                await session_nodes.main("b" * 40, "Guest", str(self.root), "0" * 64)
            start.assert_awaited_once()
        self.assertEqual(before, (self.journal.path.read_bytes(), self.repository.path.read_bytes()))
        self.assertFalse((self.helper / ".tiny-swarm-world").exists())

    def test_original_task_cannot_authorize_pending_or_switched_product(self):
        state = self.root / ".tiny-swarm-world"
        with self.lock.exclusive("platform") as lease:
            _, digest = self.link.linked_creation(self.root, lease)
            journal = state / "installation/product-upgrade.json"
            journal.write_text('{"stage":"completed"}')
            with self.assertRaisesRegex(ValueError, "Unverified product"):
                self.link.linked_creation(self.root, lease, digest)
            with patch("tiny_swarm_world.infrastructure.composition_product.inspect_wsl_product_transition") as verify:
                with self.assertRaisesRegex(ValueError, "separate session authorization"):
                    self.link.linked_creation(self.root, lease, digest)
                verify.assert_called_once_with(self.root, lease)
            journal.unlink()
            (state / "product").mkdir()
            (state / "product/active").symlink_to(state / "missing")
            with self.assertRaisesRegex(ValueError, "session authorization"):
                self.link.linked_creation(self.root, lease, digest)

    def test_incomplete_or_changed_journal_never_authorizes_start(self):
        with self.lock.exclusive("platform") as lease:
            _, digest = self.link.linked_creation(self.root, lease)
            with self.journal.exclusive(lease):
                changed = self.checkpoint.model_copy(update={"generation": 1})
                self.journal.save(changed, expected=self.checkpoint, lease=lease)
                with self.assertRaises(ValueError):
                    self.link.linked_creation(self.root, lease, digest)
                incomplete = changed.model_copy(update={"generation": 2, "installation_committed": False})
                self.journal.save(incomplete, expected=changed, lease=lease)
                with self.assertRaises(ValueError):
                    self.link.linked_creation(self.root, lease)

    def test_alias_or_foreign_binding_refused_before_link(self):
        import os
        alias = self.helper / "alias"
        alias.symlink_to(self.root, target_is_directory=True)
        with (
            patch.dict(os.environ, WSL_DISTRO_NAME="Guest"),
            patch.object(Path, "cwd", return_value=self.helper),
            patch.object(self.link.workspace, "verify_checkout") as checkout,
            patch.object(self.link.workspace, "directory"),
            patch.object(self.link.binding, "verify", side_effect=ValueError("foreign binding")),
        ):
            for root in (self.helper, alias):
                with self.assertRaises(ValueError):
                    self.link.qualify_installation(root, "Guest")
            checkout.assert_not_called()
            with self.assertRaisesRegex(ValueError, "foreign binding"):
                self.link.qualify_installation(self.root, "Guest")
            checkout.assert_called_once_with(self.root, self.legacy)
