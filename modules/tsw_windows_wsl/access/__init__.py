"""Operator-only WSL stdio and certificate provisioning helpers."""
import os


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def private_directory(path):
    require(path.is_absolute() and path.resolve() == path and path.is_dir()
            and path.stat().st_uid == os.getuid() and path.stat().st_mode & 0o077 == 0,
            "Expected a private owner-only directory")
