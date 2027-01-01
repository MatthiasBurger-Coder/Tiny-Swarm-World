"""Pinned Incus transaction checks."""
from pathlib import Path
import unittest
from unittest.mock import Mock, patch

from tiny_swarm_world.infrastructure.adapters import incus_packages as packages
from tiny_swarm_world.infrastructure.adapters.native_package_manager import AptHostPackageManager


class IncusPackagesTests(unittest.TestCase):
    def test_require_matching_stable_packages(self):
        runner = Mock()
        result = runner.run_text.return_value
        result.returncode = 0
        result.stdout = "1:7.8-ubuntu26.04-202612181627\n" * 3
        packages.check_installed(runner)
        for result.stdout in ("7.8~rc1\n" * 3, "7.8\n" * 2, "7.8\n7.8\n7.7\n"):
            with self.assertRaises(RuntimeError):
                packages.check_installed(runner)

    def test_direct_install_on_both_releases(self):
        for release, (version, pins) in packages.RELEASES.items():
            with (patch.object(packages, "require_clean", return_value=release),
                  patch.object(packages, "download") as download,
                  patch.object(packages, "install") as install,
                  patch("builtins.input", return_value="yes")):
                packages.provision(Mock())
                self.assertEqual([c.args[2] for c in download.call_args_list], list(pins.values()))
                self.assertTrue(all(version in c.args[0] for c in download.call_args_list))
                self.assertEqual(install.call_args.args[-1], release)

    def test_declined_download(self):
        with (patch.object(packages, "require_clean", return_value="24.04"),
              patch.object(packages, "download") as download,
              patch("builtins.input", return_value="no"), self.assertRaises(KeyboardInterrupt)):
            packages.provision(Mock())
        download.assert_not_called()

    def test_no_distro_install_after_provision(self):
        runner = Mock()
        runner.run_text.return_value.returncode = 0
        provision = Mock(side_effect=lambda verify: verify())
        manager = AptHostPackageManager(runner, target_snapshot=lambda: "same")
        with (patch.object(manager, "missing", side_effect=[("incus",), ()]),
              patch.object(packages, "provision", provision)):
            manager.install(("incus",))
        provision.assert_called_once()
        self.assertEqual(runner.run_text.call_count, 1)
        self.assertIn("update", runner.run_text.call_args.args[0])

    def test_exact_trio_and_new_dependencies_only(self):
        lines = [f"Inst {name} (1:{packages.VERSION} local [amd64])" for name in packages.PACKAGES]
        plan = "\n".join(lines + ["Inst dependency (2.1 Ubuntu [amd64])"] +
                         [f"Conf {name} (configured)" for name in (*packages.PACKAGES, "dependency")])
        self.assertIn("dependency=2.1", packages.transaction(plan))
        for bad in (plan + "\nConf unrelated", plan + "\nRemv foo", plan + "\nInst other [1] (2 local)", lines[0],
                    plan.replace(packages.VERSION, "0.1"), plan + "\nInst broken"):
            with self.subTest(bad=bad), self.assertRaises(RuntimeError):
                packages.transaction(bad)

    def test_rejects_staging_outside_system_cache_before_copy(self):
        with (patch.object(packages, "run_process"),
              patch.object(packages, "privileged", return_value="/var/tmp/tsw-incus.0123456789") as privileged):
            with self.assertRaisesRegex(RuntimeError, "private package storage"):
                packages.install(Path("/unused"), Mock())
            privileged.assert_called_once_with("/usr/bin/mktemp", "-d", "/var/cache/tsw-incus.XXXXXXXXXX")

    def test_changed_transaction_does_not_install(self):
        with (patch.object(packages, "run_process"), patch("builtins.input", return_value="yes"),
              patch.object(packages, "transaction", side_effect=[("a=1",), ("a=2",)]),
              patch.object(packages, "privileged") as privileged):
            privileged.side_effect = ["/var/cache/tsw-incus.0123456789",
                                      *[value for digest in packages.PACKAGES.values() for value in ("", digest)],
                                      "first", "second", "", ""]
            with self.assertRaisesRegex(RuntimeError, "plan changed"):
                packages.install(Path("/unused"), Mock())
            self.assertFalse(any("--yes" in item.args for item in privileged.call_args_list))

    def test_apt_request_matches_simulation_and_checks_root_copies(self):
        with (patch.object(packages, "run_process"), patch("builtins.input", return_value="yes"),
              patch.object(packages, "transaction", return_value=("a=1",)),
              patch.object(packages, "privileged") as privileged):
            root = "/var/cache/tsw-incus.0123456789"
            privileged.side_effect = [root, "", "wrong", "", ""]
            with self.assertRaisesRegex(RuntimeError, "checksum"):
                packages.install(Path("/unused"), Mock())
            privileged.side_effect = [root, *[value for digest in packages.PACKAGES.values() for value in ("", digest)],
                                      "first", "second", "", "", ""]
            packages.install(Path("/unused"), Mock())
            calls = [c.args for c in privileged.call_args_list if c.args[0] == "/usr/bin/apt-get"]
            self.assertEqual(3, len(calls))
            self.assertEqual((*calls[0], "a=1"), calls[1])
            self.assertEqual(tuple("--yes" if arg == "--simulate" else arg for arg in calls[1]), calls[2])
