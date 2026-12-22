"""Provision and verify the WSL2 Noble certificate runtime without changing system Python."""
import hashlib
import json
import os
from pathlib import Path
import platform
import shutil
import stat
import subprocess
import sys
import tempfile
import urllib.request
import venv

ROOT = Path("/opt/tsw-wsl-access-1")
PYTHON = ROOT / "bin/python3"
SITE = ROOT / "lib/python3.12/site-packages"
PIP = "pip-26.3.1-py3-none-any.whl"
WHEELS = {
    PIP: "5a08f47025d7d2502ca1434017098ba9ad26ab253cbfde8065aa4accc0d22afb",
    "cryptography-51.0.1-cp311-abi3-manylinux_2_34_x86_64.whl":
        "17805e0fa1d90997b0841d4091e7f96b333af9ad5807f6dfee3ea2e630f5ed54",
    "cffi-2.1.1-cp312-cp312-manylinux2014_x86_64.manylinux_2_17_x86_64.whl":
        "c1453022f490d2459a11819d83ad1d586e9ff65a12ac3e705ffebd46d3685dcf",
    "pycparser-3.12-py3-none-any.whl": "a076f3f489b39b43ed13563a1dafe42447445bec2e294154ec5c57fcdda4c85e",
}


def check(condition, message):
    if not condition:
        raise ValueError(message)


def protected(path):
    info = path.lstat()
    check(info.st_uid == 0 and not info.st_mode & 0o022 and
          (stat.S_ISDIR(info.st_mode) or stat.S_ISREG(info.st_mode)),
          "Unsafe WSL access runtime path")


def inventory():
    rows = []
    for path in sorted(ROOT.rglob("*")):
        protected(path)
        if path.is_file() and path != ROOT / "manifest":
            check(path.suffix != ".pth", "Unexpected Python startup hook")
            rows.append(f"{hashlib.sha256(path.read_bytes()).hexdigest()}  {path.relative_to(ROOT)}")
    return "\n".join(rows) + "\n"


def verify():
    for path in (*reversed(ROOT.parents), ROOT):
        protected(path)
    actual = inventory()
    check((ROOT / "manifest").read_text() == actual, "WSL access runtime drift")
    check(PYTHON.read_bytes() == Path("/usr/bin/python3").read_bytes() and
          "include-system-site-packages = false" in (ROOT / "pyvenv.cfg").read_text().splitlines(),
          "Reprovision WSL access after a Python change")


def wheel_bytes(path):
    protected(path)
    check(path.is_file() and path.stat().st_size <= 16 * 1024 * 1024, "Invalid wheel file")
    data = path.read_bytes()
    check(hashlib.sha256(data).hexdigest() == WHEELS[path.name], "WSL access wheel digest mismatch")
    return data


def download(destination):
    """Fetch only the locked release artifacts as the unprivileged operator."""
    check(os.geteuid() != 0, "Download as the guest owner")
    destination.mkdir(mode=0o700)
    for name, digest in WHEELS.items():
        project, version, _ = name.split("-", 2)
        with urllib.request.urlopen(f"https://pypi.org/pypi/{project}/{version}/json", timeout=30) as response:
            release = json.load(response)
        item, = (row for row in release["urls"] if row["filename"] == name)
        check(not release["info"]["yanked"] and not item["yanked"] and item["digests"]["sha256"] == digest
              and item["url"].startswith("https://files.pythonhosted.org/"), "Unapproved wheel metadata")
        with urllib.request.urlopen(item["url"], timeout=60) as response:
            data = response.read(16 * 1024 * 1024)
        check(hashlib.sha256(data).hexdigest() == digest, "Unexpected wheel bytes")
        with (destination / name).open("xb") as file:
            file.write(data)


def provision(source):
    check(os.geteuid() == 0 and platform.machine() == "x86_64" and sys.version_info[:2] == (3, 12)
          and "wsl2" in platform.release().lower()
          and platform.freedesktop_os_release().get("VERSION_ID") == "24.04"
          and platform.freedesktop_os_release().get("ID") == "ubuntu", "Requires the dedicated Noble WSL2 guest")
    check(source.is_absolute() and ".." not in source.parts, "Expected absolute wheel directory")
    for path in (*reversed(ROOT.parents), *reversed(source.parents), source):
        protected(path)
    if os.path.lexists(ROOT):
        verify()
        return
    os.umask(0o022)
    with tempfile.TemporaryDirectory(dir=ROOT.parent) as temp:
        stage = Path(temp)
        for name in WHEELS:
            (stage / name).write_bytes(wheel_bytes(source / name))
        ROOT.mkdir(mode=0o700)
        try:
            venv.EnvBuilder(with_pip=False, symlinks=False).create(ROOT)
            # The unused lib64 alias would allow a second path into the environment.
            if (ROOT / "lib64").is_symlink():
                (ROOT / "lib64").unlink()
            bootstrap = "import runpy,sys; sys.path.insert(0,sys.argv.pop(1)); runpy.run_module('pip',run_name='__main__')"
            subprocess.run([PYTHON, "-I", "-B", "-c", bootstrap, str(stage / PIP),
                            "--isolated", "install", "--no-index", "--no-cache-dir", "--no-compile",
                            "--only-binary=:all:", *(str(stage / n) for n in WHEELS if n != PIP)],
                           env={"PATH": "/usr/bin:/bin", "PIP_CONFIG_FILE": "/dev/null"}, check=True)
            (ROOT / "manifest").write_text(inventory())
            verify()
            subprocess.run([PYTHON, "-I", "-B", "-c", "from cryptography import x509; import _cffi_backend"],
                           check=True)
            ROOT.chmod(0o755)
        except BaseException:
            shutil.rmtree(ROOT)
            raise


def launch():
    check(sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode and os.geteuid() != 0,
          "Use /usr/bin/python3 -I -S -B as the guest owner")
    verify()
    os.execv(PYTHON, [str(PYTHON), "-I", "-B", str(Path(__file__).with_name("wsl_access.py")), *sys.argv[1:]])


if __name__ == "__main__":
    try:
        if sys.argv[1:2] == ["--download"] and len(sys.argv) == 3:
            download(Path(sys.argv[2]))
        elif sys.argv[1:2] == ["--install-from"] and len(sys.argv) == 3:
            check(sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode, "Use -I -S -B")
            provision(Path(sys.argv[2]))
        else:
            launch()
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        sys.exit(f"WSL access runtime unavailable ({type(error).__name__}). Check provisioning and integrity.")
