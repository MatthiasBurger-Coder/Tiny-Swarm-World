import hashlib
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import Mock

from targets import Binding, Context, Denied, Observation, Target, linux_enrolled, resolve


class TargetTests(unittest.TestCase):
    def setUp(self):
        self.approved = {
            Target.LINUX: Binding("fixture-linux"),
            Target.WINDOWS: Binding("fixture-host"),
            Target.GUEST: Binding("fixture-guest", "fixture-host", "selected"),
        }
        self.seen = {
            target: Observation(target, binding, frozenset({
                "python3", "git", "powershell", "wsl2", "linux-shell"
            }), pinned=True, linux_enrollment_verified=target is Target.LINUX)
            for target, binding in self.approved.items()
        }
        self.port = Mock()
        self.port.approved.side_effect = self.approved.get
        self.port.observe.side_effect = self.seen.get

    def test_three_distinct_contexts(self):
        contexts = [resolve(self.port, target) for target in Target]
        self.assertEqual(contexts, [Context(Target.LINUX), Context(Target.WINDOWS),
                                    Context(Target.GUEST, Target.WINDOWS)])
        self.assertNotIn("fixture", repr(contexts))
        self.assertNotIn("selected", repr(contexts))

    def test_changed_identity_even_on_pinned_route(self):
        original = self.seen[Target.WINDOWS]
        self.seen[Target.WINDOWS] = replace(original, binding=Binding("changed"))
        with self.assertRaises(Denied) as error:
            resolve(self.port, Target.WINDOWS)
        self.assertEqual(str(error.exception), "IDENTITY_MISMATCH")
        self.assertNotIn("fixture", repr(original))
        self.assertEqual(self.approved[Target.WINDOWS], original.binding)

    def test_missing_approval_and_wrong_parent_prevent_guest_probe(self):
        del self.approved[Target.LINUX]
        with self.assertRaisesRegex(Denied, "ENROLLMENT_MISSING"):
            resolve(self.port, Target.LINUX)
        self.port.observe.assert_not_called()
        self.approved[Target.GUEST] = Binding("guest", "different", "selected")
        with self.assertRaisesRegex(Denied, "PARENT_MISMATCH"):
            resolve(self.port, Target.GUEST)
        self.port.observe.assert_called_once_with(Target.WINDOWS)

    def test_guest_requires_exact_distribution(self):
        guest = self.seen[Target.GUEST]
        self.seen[Target.GUEST] = replace(guest, binding=replace(guest.binding, distribution="other"))
        with self.assertRaisesRegex(Denied, "IDENTITY_MISMATCH"):
            resolve(self.port, Target.GUEST)

    def test_platform_capabilities_and_pins(self):
        linux = self.seen[Target.LINUX]
        for field in (dict(platform=Target.GUEST), dict(capabilities=frozenset()),
                      dict(pinned=False), dict(linux_enrollment_verified=False)):
            with self.subTest(field=field), self.assertRaises(Denied):
                self.seen[Target.LINUX] = replace(linux, **field)
                resolve(self.port, Target.LINUX)
        with self.assertRaisesRegex(Denied, "CAPABILITY_MISSING"):
            resolve(self.port, Target.WINDOWS, frozenset({"pester5"}))

    def test_probe_errors_are_sanitized(self):
        self.port.observe.side_effect = RuntimeError("private diagnostic")
        with self.assertRaises(Denied) as error:
            resolve(self.port, Target.WINDOWS)
        self.assertEqual(str(error.exception), "OBSERVATION_UNAVAILABLE")
        self.assertIsNone(error.exception.__context__)

    def test_enrollment_file(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            machine = root / "machine"
            machine.write_bytes(b"fixture\n")
            record = root / "record"
            self.assertFalse(linux_enrolled(record, machine))
            self.assertFalse(record.exists())
            record.write_text(hashlib.sha256(machine.read_bytes()).hexdigest() + "\n")
            record.chmod(0o600)
            self.assertTrue(linux_enrolled(record, machine))
            link = root / "link"
            link.symlink_to(record)
            self.assertFalse(linux_enrolled(link, machine))
            record.chmod(0o640)
            self.assertFalse(linux_enrolled(record, machine))
            record.chmod(0o600)
            machine.write_bytes(b"changed")
            self.assertFalse(linux_enrolled(record, machine))


if __name__ == "__main__":
    unittest.main()
