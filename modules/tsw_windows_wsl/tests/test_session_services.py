import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, Mock, patch

from modules.tsw_windows_wsl import session_services as services


class ServiceTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.manager = Mock(services=services.SERVICES)
        self.manager.pin.return_value = ("digest", "node", "net", {})
        self.tasks = {name: services.Task(name, str(i) * 64, True)
                      for i, name in enumerate(services.SERVICES)}
        self.manager.observe.side_effect = lambda name, pin: self.tasks[name]
        self.name = services.SERVICES[0]
        self.orphan = services.Task("old", "a" * 64, False)
        self.reserve = Mock()
        self.sleep = AsyncMock()

    async def recover(self):
        await services.reconcile(self.manager, "digest", "1-42", self.reserve, self.sleep)

    async def test_platform_replaces_only_detached_swagger_nginx_and_jenkins_after_reboot(self):
        await self.check_platform_recovery(("swagger_swagger-nginx", "jenkins_jenkins"))

    async def test_platform_replaces_only_the_four_original_detached_tasks(self):
        await self.check_platform_recovery(("nexus_nexus", "traefik_traefik", "swagger_swagger-ui",
                                            "service-access_service-access-nginx"))

    async def check_platform_recovery(self, detached):
        manager = services.Manager(Mock(intent=Mock(node_name="swarm-manager"), instance_uuid="uuid"),
                                   Mock(), platform=True)
        self.assertEqual(manager.services, ("nexus_nexus", "traefik_traefik", "swagger_swagger-ui",
                                            "service-access_service-access-nginx", "swagger_swagger-nginx",
                                            "jenkins_jenkins"))
        self.manager.services = manager.services
        self.tasks = {name: services.Task(name, str(i) * 64, name not in detached)
                      for i, name in enumerate(manager.services)}
        old = {name: self.tasks[name] for name in detached}

        def replace(cid):
            name, = [key for key, task in old.items() if task.container == cid]
            self.tasks[name] = services.Task("new", "f" * 64, True)

        self.manager.stop.side_effect = replace
        await self.recover()
        await self.recover()
        self.assertEqual([call.args[0] for call in self.manager.stop.call_args_list],
                         [old[name].container for name in detached])
        self.assertEqual([call.args for call in self.reserve.call_args_list],
                         [("1-42", name) for name in detached])
        cid = "a" * 64
        manager.docker = Mock(return_value=cid)
        manager.stop(cid)
        manager.docker.assert_called_once_with("stop", "--timeout", "30", cid, timeout=45)
        manager.docker.return_value = "b" * 64
        with self.assertRaises(ValueError):
            manager.stop(cid)

    async def test_no_stop_on_healthy_or_converging_tasks(self):
        await self.recover()
        await services.reconcile(self.manager, "digest", "1-42", check_only=True)
        healthy = self.tasks[self.name]
        self.tasks[self.name] = self.orphan
        self.sleep.side_effect = lambda _: self.tasks.update({self.name: healthy})
        await self.recover()
        await services.reconcile(self.manager, "digest", "1-42", check_only=True)
        self.reserve.assert_not_called()
        self.manager.stop.assert_not_called()
        self.assertEqual(self.manager.swagger.call_count, 2)

    async def test_second_snapshot_waits_for_pending_task_without_claim(self):
        readings = [self.orphan, services.PendingTask(), self.tasks[self.name], self.tasks[self.name]]
        self.manager.services = (self.name,)
        self.manager.observe.side_effect = readings
        await self.recover()
        self.assertEqual([call.args for call in self.sleep.await_args_list], [(10,), (5,)])
        self.reserve.assert_not_called()
        self.manager.stop.assert_not_called()

    async def test_preclaim_observation_can_converge_without_mutation(self):
        self.manager.services = (self.name,)
        self.manager.observe.side_effect = [self.orphan, self.orphan, services.PendingTask(),
                                            self.tasks[self.name], self.tasks[self.name]]
        await self.recover()
        self.reserve.assert_not_called()
        self.manager.stop.assert_not_called()

    async def test_pending_snapshot_exhaustion_and_pin_drift_are_distinct(self):
        self.manager.observe.side_effect = services.PendingTask()
        with self.assertRaisesRegex(services.ObservationTimeout, "initial"):
            await self.recover()
        self.assertEqual(self.manager.pin.call_count, 24)
        self.manager.pin.reset_mock()
        self.manager.pin.return_value = ("changed", "node", "net", {})
        with self.assertRaisesRegex(ValueError, "ownership"):
            await self.recover()
        self.manager.pin.assert_called_once()
        self.reserve.assert_not_called()
        self.manager.stop.assert_not_called()

    async def test_reserves_then_replaces_only_persistent_missing_attachment(self):
        self.tasks[self.name] = self.orphan

        def replace(cid):
            self.reserve.assert_called_once_with("1-42", self.name)
            self.tasks[self.name] = services.Task("new", "b" * 64, True)

        self.manager.stop.side_effect = replace
        await self.recover()
        self.manager.stop.assert_called_once_with(self.orphan.container)
        await services.reconcile(self.manager, "digest", "1-42", check_only=True)
        self.manager.swagger.assert_called_once()

    async def test_no_second_stop_if_first_replacement_never_attaches(self):
        self.tasks[self.name] = self.tasks[services.SERVICES[1]] = self.orphan
        with self.assertRaises(ValueError):
            await self.recover()
        self.manager.stop.assert_called_once()
        self.manager.swagger.assert_not_called()

    async def test_final_task_change_and_digest_drift_veto_stop(self):
        self.tasks[self.name] = self.orphan
        self.reserve.side_effect = lambda *_: self.tasks.update({self.name: services.Task("other", "c" * 64, False)})
        with self.assertRaises(ValueError):
            await self.recover()
        self.manager.pin.return_value = ("changed", "node", "net", {})
        with self.assertRaises(ValueError):
            await self.recover()
        self.manager.stop.assert_not_called()

    async def test_duplicate_claim_and_failed_probe_cannot_report_success(self):
        self.manager.swagger.side_effect = ValueError()
        with self.assertRaises(ValueError):
            await services.reconcile(self.manager, "digest", "1-42", check_only=True)
        self.tasks[self.name] = self.orphan
        with self.assertRaises(ValueError):
            await services.reconcile(self.manager, "digest", "1-42", check_only=True)
        self.reserve.side_effect = FileExistsError()
        with self.assertRaises(FileExistsError):
            await self.recover()
        self.manager.stop.assert_not_called()

    def test_only_corroborated_absence_can_trigger_replacement(self):
        endpoint = dict(NetworkID="net", EndpointID="", IPAddress="")
        members = {"other": {}}
        self.assertFalse(services.attached("id", "net", endpoint, members))
        for bad, inventory in ((endpoint, {}), (endpoint, {"id": {}}),
                               (dict(endpoint, NetworkID="foreign"), members),
                               (dict(endpoint, IPAddress="192.0.2.1"), members)):
            with self.assertRaises((ValueError, KeyError)):
                services.attached("id", "net", bad, inventory)
        self.assertTrue(services.attached("id", "net", dict(endpoint, EndpointID="e", IPAddress="192.0.2.1"),
                                         {"id": dict(EndpointID="e", IPv4Address="192.0.2.1/24")}))

    def test_exclusive_claim_survives_reentry(self):
        with tempfile.TemporaryDirectory() as root, patch.object(services.workspace, "operator_home", return_value=Path(root)), \
                patch.object(services.workspace, "directory"):
            services.claim("1-42", self.name)
            with self.assertRaises(FileExistsError):
                services.claim("1-42", self.name)
            services.claim("1-43", self.name)
            with self.assertRaises(ValueError):
                services.claim("1-43", "other")

    def test_manager_requires_network_and_task_ownership_before_classifying_loss(self):
        manager = services.Manager(Mock(intent=Mock(node_name="swarm-manager"), instance_uuid="uuid"), Mock())
        cid, task = "a" * 64, "t" * 25
        pin = ("digest", "manager", "net", {self.name: "svc"})
        labels = {"com.docker.swarm.task.id": task, "com.docker.swarm.service.id": "svc",
                  "com.docker.swarm.service.name": self.name}
        networks = {services.NETWORK: dict(NetworkID="net", EndpointID="", IPAddress="")}
        record = dict(ID=task, ServiceID="svc", NodeID="manager", DesiredState="running",
                      Status=dict(State="running", ContainerStatus=dict(ContainerID=cid)),
                      NetworksAttachments=[dict(Network=dict(ID="net"))])
        manager.docker = Mock(return_value=task)
        manager.inspect = Mock(side_effect=lambda kind, *_: {
            "task": record, "container": [cid, "running", labels, networks], "network": {"other": {}},
        }[kind])
        self.assertFalse(manager.observe(self.name, pin).attached)
        record["NodeID"] = "foreign"
        with self.assertRaises(ValueError):
            manager.observe(self.name, pin)
        record["NodeID"] = "manager"
        networks.clear()
        with self.assertRaises(ValueError):
            manager.observe(self.name, pin)
