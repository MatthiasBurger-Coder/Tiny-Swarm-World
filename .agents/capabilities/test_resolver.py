"""Run from the consumer root with python3 -B .agents/capabilities/test_resolver.py."""

import json
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import resolver


class CapabilityTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.cache = self.root / "cache"
        self.path = "workflows/demo/WORKFLOW.md"
        self.dep = "workflows/demo/guard.md"
        self.routes = {
            "review": {"files": [self.path], "requires": ["guard"]},
            "guard": {"files": [self.dep], "requires": []},
        }
        self.data = {self.path: b"first", self.dep: b"required"}
        self.lock = {
            "schema": 1,
            "source": resolver.UPSTREAM,
            "revision": "a" * 40,
            "files": {p: resolver.digest(v) for p, v in self.data.items()},
        }

    def select(self, **args):
        return resolver.resolve(self.routes, ["review"], self.lock, self.cache, **args)

    def test_project_profile(self):
        profile = resolver.read_json(resolver.HERE / "routes.json")
        lock = resolver.read_json(resolver.LOCK)
        resolver.check_revision(lock["revision"])
        self.assertEqual(lock["source"], resolver.UPSTREAM)
        routes = profile["routes"]
        self.assertEqual(resolver.closure(routes, routes, lock["files"]), lock["files"])
        start = profile["skills"]["workflow-executor"]
        expected = resolver.closure(routes, ["transitions", "review", "trace", "finish"], lock["files"])
        self.assertEqual(resolver.closure(routes, [start], lock["files"]), expected)
        for skill, name in profile["skills"].items():
            entry = resolver.PROJECT / ".agents" / "skills" / skill / "SKILL.md"
            self.assertTrue(entry.is_file(), skill)
            self.assertIn(name, routes)
        self.assertEqual(profile["skills"]["three-amigos-requirement-gatekeeper"], "review")

    def test_cold_then_offline(self):
        with patch.object(resolver, "fetch", side_effect=lambda rev, path, *_: self.data[path]) as fetch:
            self.lock["files"]["workflows/demo/unused.md"] = "0" * 64
            result = self.select(online=True)
            self.assertEqual(list(result), [self.dep, self.path])
            self.assertEqual(fetch.call_count, 2)
        self.assertEqual(self.select(), result)
        self.assertEqual(resolver.active_routes(self.cache, self.routes, self.lock), ["review"])
        self.lock["revision"] = "b" * 40
        with self.assertRaisesRegex(ValueError, "differs"):
            resolver.active_routes(self.cache, self.routes, self.lock)
        self.assertEqual(len(list((self.cache / "objects").iterdir())), 2)

    def test_read_only_never_activates(self):
        with patch.object(resolver, "fetch", side_effect=lambda rev, path, *_: self.data[path]):
            self.assertEqual(self.select(read_only=True)[self.path], "first")
        self.assertFalse(self.cache.exists())

    def test_bad_cache_or_missing_pin_keeps_selection(self):
        with patch.object(resolver, "fetch", side_effect=lambda rev, path, *_: self.data[path]):
            self.select()
        pointer = next((self.cache / "active").iterdir())
        previous = pointer.read_bytes()
        blob = self.cache / "objects" / self.lock["files"][self.path]
        blob.write_bytes(b"corrupt")
        with self.assertRaisesRegex(ValueError, "integrity"):
            self.select()
        blob.unlink()
        with self.assertRaisesRegex(ValueError, "cache miss"):
            self.select()
        with patch.object(resolver, "fetch", return_value=b"wrong"):
            with self.assertRaisesRegex(ValueError, "integrity"):
                self.select(online=True)
        self.assertEqual(pointer.read_bytes(), previous)

    def test_reject_ambiguous_or_untrusted_selection(self):
        for path in ["../escape.md", "workflows/../file.md", "/tmp/file.md", "workflows/x/run.py"]:
            with self.assertRaises(ValueError):
                resolver.check_path(path)
        with self.assertRaises(ValueError):
            resolver.unique([("scope", 1), ("scope", 2)])
        with self.assertRaises(ValueError):
            resolver.check_revision("main")
        with self.assertRaises(ValueError):
            resolver.closure(self.routes, ["unknown"], {})
        self.lock["source"] = "other"
        with self.assertRaisesRegex(ValueError, "source"):
            self.select()
        self.lock["source"] = resolver.UPSTREAM
        self.routes["guard"]["requires"] = ["review"]
        with self.assertRaisesRegex(ValueError, "cyclic"):
            self.select()
        self.assertFalse(self.cache.exists())

    def test_workflow_start_rejects_mismatch(self):
        lock = resolver.read_json(resolver.LOCK)
        profile = resolver.read_json(resolver.HERE / "routes.json")
        start = profile["skills"]["workflow-executor"]
        pins = resolver.closure(profile["routes"], [start], lock["files"])
        blob = self.cache / "objects" / next(iter(pins.values()))
        blob.parent.mkdir(parents=True)
        blob.write_bytes(b"mismatch")
        result = subprocess.run(
            [resolver.sys.executable, "-B", resolver.__file__, "workflow-executor", "--offline"],
            env={**resolver.os.environ, "AI_CAPABILITIES_CACHE": str(self.cache)},
            capture_output=True, text=True, check=False,
        )
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(result.stdout, "")
        self.assertIn("integrity failure", result.stderr)
        self.assertIn("--source", result.stderr)
        self.assertFalse(resolver.pointer(self.cache).exists())

    def test_explicit_update_interruption_and_offline_rollback(self):
        source = self.root / "source"
        source.mkdir()
        subprocess.run(["git", "init", "-q", str(source)], check=True)
        for path, data in self.data.items():
            dest = source / path
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(data)

        def commit():
            resolver.git(source, "add", "workflows")
            tree = resolver.git(source, "write-tree").decode().strip()
            revision = resolver.git(
                source, "-c", "user.name=Fixture", "-c", "user.email=fixture@example.invalid",
                "commit-tree", tree, "-m", "test",
            ).decode().strip()
            return resolver.propose(source, revision, self.routes)

        old = commit()
        resolver.git(source, "update-ref", "refs/heads/main", old["revision"])
        self.lock = old
        self.select(source=source)
        pointer = next((self.cache / "active").iterdir())
        (source / self.path).write_bytes(b"second")
        updated = commit()
        resolver.git(source, "update-ref", "refs/heads/main", updated["revision"])
        moved = resolver.resolve(self.routes, ["review"], old, self.root / "cold", source)
        self.assertEqual(moved[self.path], "first")
        self.assertEqual(self.select()[self.path], "first")
        self.assertEqual(json.loads(pointer.read_bytes())["revision"], old["revision"])
        self.lock = updated
        with self.assertRaisesRegex(ValueError, "cache miss"):
            self.select()
        self.select(source=source, read_only=True)
        self.assertEqual(json.loads(pointer.read_bytes())["revision"], old["revision"])
        original = resolver.os.replace

        def interrupt(temp, dest):
            if dest == pointer:
                raise OSError("interrupted")
            original(temp, dest)

        with patch.object(resolver.os, "replace", side_effect=interrupt):
            with self.assertRaisesRegex(OSError, "interrupted"):
                self.select(source=source)
        self.assertEqual(json.loads(pointer.read_bytes())["revision"], old["revision"])
        self.assertEqual(self.select()[self.path], "second")
        self.lock = old
        self.assertEqual(self.select()[self.path], "first")
        self.assertEqual(json.loads(pointer.read_bytes())["revision"], old["revision"])


if __name__ == "__main__":
    unittest.main()
