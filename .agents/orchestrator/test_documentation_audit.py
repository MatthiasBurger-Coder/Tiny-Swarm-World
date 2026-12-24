import unittest
from pathlib import Path
from unittest.mock import patch

from documentation_audit import OWNERS, ROOT, audit


class DocumentationAuditTests(unittest.TestCase):
    def changed(self, path, transform):
        read = Path.read_text

        def fixture(item, *args, **kwargs):
            text = read(item, *args, **kwargs)
            return transform(text) if item == ROOT / path else text

        with patch.object(Path, "read_text", fixture):
            return audit()

    def test_windows_route(self):
        self.assertEqual(audit(), [])

    def test_conflicting_prompt(self):
        path = Path(".agents/prompts/workflow-execute.md")
        errors = self.changed(path, lambda text: text + "\nRun tests on Linux only.")
        self.assertIn(f"{path}: conflicting platform instruction", errors)

    def test_missing_adapter(self):
        errors = self.changed(OWNERS, lambda s: s.replace("/native_windows.py", "/absent.py"))
        self.assertTrue(any(str(OWNERS) in error and "absent.py" in error for error in errors))

    def test_duplicate_owner(self):
        def duplicate(text):
            row = next(line for line in text.splitlines() if "[Native Windows execution]" in line)
            return text + "\n" + row

        self.assertTrue(any("duplicate rule" in error for error in self.changed(OWNERS, duplicate)))
