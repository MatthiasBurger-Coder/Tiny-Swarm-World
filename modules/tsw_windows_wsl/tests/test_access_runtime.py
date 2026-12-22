"""Verify the certificate launcher boundary without installing packages."""
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from modules.tsw_windows_wsl import access_runtime as runtime


class AccessRuntimeTests(unittest.TestCase):
    def test_windows_uses_same_isolated_launcher(self):
        windows = Path(runtime.__file__).with_name("windows_access.ps1").read_text()
        self.assertIn("'/usr/bin/python3','-I','-S','-B',", windows)
        self.assertIn("'modules/tsw_windows_wsl/access_runtime.py','--export'", windows)

    def test_unit_helper_imports_without_site_packages(self):
        helper = Path(runtime.__file__).parent / "access/install_units.py"
        subprocess.run([sys.executable, "-I", "-S", "-B", "-c",
                        "import runpy,sys; runpy.run_path(sys.argv[1]); assert 'cryptography' not in sys.modules",
                        str(helper)], check=True)

    def test_missing_and_modified_wheels_are_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / runtime.PIP
            with self.assertRaises(FileNotFoundError):
                runtime.wheel_bytes(path)
            path.write_bytes(b"modified")
            with patch.object(runtime, "protected"), self.assertRaisesRegex(ValueError, "digest"):
                runtime.wheel_bytes(path)

    def test_symlink_and_writable_parent_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "runtime"
            path.symlink_to(directory)
            with self.assertRaises(ValueError):
                runtime.protected(path)
            path.unlink()
            path.mkdir()
            path.chmod(0o777)
            with self.assertRaises(ValueError):
                runtime.protected(path)

    def test_changed_interpreter_and_startup_hooks_block_launch(self):
        with tempfile.TemporaryDirectory() as directory, patch.object(runtime, "ROOT", Path(directory)), \
                patch.object(runtime, "protected"), patch.object(runtime.os, "execv") as execute, \
                patch.object(runtime.os, "geteuid", return_value=1000), patch.object(runtime.sys, "flags") as flags, \
                patch.object(runtime.sys, "dont_write_bytecode", True):
            flags.isolated = flags.no_site = True
            binary = Path(directory) / "python3"
            binary.write_bytes(b"initial")
            (Path(directory) / "manifest").write_text(runtime.inventory())
            binary.write_bytes(b"replacement")
            with self.assertRaisesRegex(ValueError, "drift"):
                runtime.launch()
            (Path(directory) / "site.pth").touch()
            with self.assertRaisesRegex(ValueError, "startup hook"):
                runtime.launch()
            execute.assert_not_called()

    def test_validated_launch_keeps_arguments_and_isolation(self):
        with patch.object(runtime, "verify") as verify, patch.object(runtime.os, "execv") as execute, \
                patch.object(runtime.os, "geteuid", return_value=1000), patch.object(runtime.sys, "flags") as flags, \
                patch.object(runtime.sys, "dont_write_bytecode", True), patch.object(runtime.sys, "argv", ["", "--export"]):
            flags.isolated = flags.no_site = True
            runtime.launch()
            verify.assert_called_once_with()
            execute.assert_called_once_with(runtime.PYTHON, [str(runtime.PYTHON), "-I", "-B",
                                            str(Path(runtime.__file__).with_name("wsl_access.py")), "--export"])
