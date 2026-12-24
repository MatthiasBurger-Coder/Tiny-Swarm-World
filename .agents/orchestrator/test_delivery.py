import json
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path

from delivery import Effect, Mode, Snapshot, Task, reconcile


class DeliveryTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.tree = self.root / "tree"
        self.task = Task("fixture/project", 1, 2, "feature/task", "a" * 40, "b" * 40)
        self.snapshot = Snapshot(self.task, "MERGED", True, True, "VERIFIED", True,
                                 "c" * 40, True, True, True, True, True, True)
        self.calls = []

    def observe(self):
        return self.snapshot

    def apply(self, effect, expected):
        self.assertEqual(expected, self.task)
        self.calls.append(effect)
        change = {
            Effect.MERGE: dict(state="MERGED", merge="c" * 40, integrated=True),
            Effect.CLOSE: dict(closed=True),
            Effect.REMOTE: dict(remote=False),
            Effect.WORKTREE: dict(worktree=False),
            Effect.LOCAL: dict(local=False),
        }
        self.snapshot = replace(self.snapshot, **change[effect])

    def deliver(self, mode=Mode.AUTO, grants=frozenset(Effect)):
        return reconcile(self.task, mode, grants, self, self.root, self.tree)

    def test_already_closed_cleanup_order(self):
        self.assertEqual(self.deliver(), "COMPLETE")
        self.assertEqual(self.calls, [Effect.REMOTE, Effect.WORKTREE, Effect.LOCAL])
        self.assertEqual(self.deliver(), "COMPLETE")
        self.assertEqual(len(self.calls), 3)

    def test_unconfirmed_queue_and_stale_binding(self):
        self.snapshot = replace(self.snapshot, state="QUEUED", merge=None, integrated=False)
        self.assertEqual(self.deliver(), "MERGE_UNCONFIRMED")
        file = self.root / "delivery-1-2.json"
        self.assertEqual(json.loads(file.read_bytes())["task"]["head"], self.task.head)
        for field in ("head", "base"):
            changed = replace(self.task, **{field: "e" * 40})
            self.snapshot = replace(self.snapshot, task=changed)
            self.assertEqual(self.deliver(), "STALE_BINDING")
        self.assertFalse(self.calls)

    def test_invalid_merge_id_cannot_poison_checkpoint(self):
        actual = self.snapshot
        self.snapshot = replace(actual, merge="unverified")
        self.assertEqual(self.deliver(), "MERGE_UNCONFIRMED")
        self.assertFalse(self.calls)
        self.snapshot = actual
        self.assertEqual(self.deliver(), "COMPLETE")

    def test_permissions_and_gates(self):
        for mode in (Mode.AUTHOR, Mode.CHECKPOINT, Mode.PUSH):
            self.assertEqual(self.deliver(mode), "PUBLICATION_ONLY")
        self.snapshot = replace(self.snapshot, closed=False)
        self.assertEqual(self.deliver(grants=frozenset({Effect.CLOSE})), "COMPLETE")
        self.assertEqual(self.calls, [Effect.CLOSE])
        original = self.snapshot
        for field in (dict(sonar="UNKNOWN"), dict(reviews=False), dict(ci=False), dict(accepted=False)):
            self.snapshot = replace(original, **field)
            self.assertEqual(self.deliver(), "GATES_UNVERIFIED")
        self.assertEqual(self.calls, [Effect.CLOSE])

    def test_full_sequence_and_dirty_preservation(self):
        self.snapshot = replace(self.snapshot, state="MERGEABLE", merge=None, integrated=False,
                                closed=False, owned_clean=False)
        self.assertEqual(self.deliver(), "PRESERVE_RESOURCES")
        self.assertEqual(self.calls, [Effect.MERGE, Effect.CLOSE])
        self.snapshot = replace(self.snapshot, owned_clean=True)
        self.assertEqual(self.deliver(), "COMPLETE")
        self.assertEqual(self.calls, list(Effect))

    def test_ambiguous_effect_stops_and_preserves_checkpoint(self):
        self.apply = lambda *_: None
        self.assertEqual(self.deliver(), "EFFECT_UNCONFIRMED")
        with self.assertRaises(ValueError):
            reconcile(self.task, Mode.AUTO, frozenset(Effect), self, self.tree, self.tree)


if __name__ == "__main__":
    unittest.main()
