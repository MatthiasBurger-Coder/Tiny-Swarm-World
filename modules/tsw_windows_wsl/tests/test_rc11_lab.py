"""Isolated test management only."""
import os
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, patch

from tiny_swarm_world.infrastructure import composition_rc11_lab as lab
from tiny_swarm_world.infrastructure.adapters.cli.product_upgrade import _run_request


class LabTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.enterContext(patch.dict(os.environ, {}, clear=True))
        self.context = self.enterContext(patch.object(lab, "_check_context"))
        self.run_cmd = self.enterContext(patch.object(lab.SubprocessProcessRunner, "run_text"))
        self.args = SimpleNamespace(to="beta-1-wsl13-rc11", preview=False, live=True,
                                    recover=False, approve_live=False)
        self.service = AsyncMock()
        self.consent = SimpleNamespace(accepted=True)

    async def request(self):
        return await _run_request(self.args, self.service, self.consent)

    async def test_preview_refusal_and_context_failure(self):
        self.args.preview = True
        await self.request()
        self.context.assert_not_called()
        self.args.preview = False
        self.consent.accepted = False
        with self.assertRaises(ValueError):
            await self.request()
        self.consent.accepted = True
        self.context.side_effect = ValueError
        with self.assertRaises(ValueError):
            await self.request()
        self.run_cmd.assert_not_called()
        self.service.run.assert_not_called()

    async def test_failed_auth_or_listener(self):
        for codes in ([1, 1], [1, 0, 1, 0]):
            self.run_cmd.side_effect = [SimpleNamespace(returncode=c) for c in codes]
            with self.assertRaises(ValueError):
                await self.request()
            self.service.run.assert_not_called()
            self.assertFalse(set(lab._KEYS).intersection(os.environ))

    async def test_apply_repeat_and_exception_restore(self):
        async def verify(*args, **kwargs):
            self.assertTrue(all(os.environ.get(key) for key in lab._KEYS))
            self.assertTrue(os.environ.get("TSW_SONARQUBE_POSTGRES_PASSWORD"))
            self.assertTrue(os.environ.get("TSW_INFISICAL_REDIS_PASSWORD"))
            return "checked"
        for codes in ([1, 0, 0, 0], [0, 0]):
            self.run_cmd.reset_mock()
            self.run_cmd.side_effect = [SimpleNamespace(returncode=c) for c in codes]
            self.service.run.side_effect = verify
            self.assertEqual(await self.request(), "checked")
            self.assertEqual(self.run_cmd.call_count, len(codes))
            commands = self.run_cmd.call_args_list
            self.assertEqual(commands[0].args[0], ["/usr/bin/sudo", "-n", "-v"])
            if codes[0]:
                self.assertEqual(commands[1].kwargs, {"capture_output": False})
                self.assertEqual(commands[-1].args[0], ["/usr/bin/sudo", "-k"])
            self.assertEqual(commands[1 + codes[0]].args[0],
                             ["/usr/bin/sudo", "-n", "--", "/usr/bin/ss", "-H", "-O", "-ltnp"])
            self.assertFalse(set(lab._KEYS).intersection(os.environ))
        self.run_cmd.side_effect = [SimpleNamespace(returncode=0)] * 2
        self.service.run.side_effect = RuntimeError
        with self.assertRaises(RuntimeError):
            await self.request()
        self.assertFalse(set(lab._KEYS).intersection(os.environ))

    async def test_conflict_prevents_auth(self):
        os.environ[lab._KEYS[0]] = "unrelated"
        with self.assertRaises(ValueError):
            await self.request()
        self.run_cmd.assert_not_called()

    async def test_recovery_requires_interactive_consent_and_restores_environment(self):
        self.args.recover = True
        self.args.approve_live = True
        with self.assertRaises(ValueError):
            await self.request()
        self.run_cmd.assert_not_called()
        self.args.approve_live = False
        self.run_cmd.side_effect = [SimpleNamespace(returncode=0)] * 2
        await self.request()
        self.service.run.assert_awaited_once_with(self.args.to, consent=self.consent, recovery=True)
        self.assertFalse(set(lab._KEYS).intersection(os.environ))
