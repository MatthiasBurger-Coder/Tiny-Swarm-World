"""Descriptor-based admission and creation for native protected state."""

import os
from pathlib import Path
import stat


class ProtectedStateError(OSError):
    """Report the exact blocked entry without exposing its contents."""

    def __init__(self, path: Path, guidance: str) -> None:
        super().__init__(f"{str(path)!r}: {guidance}")


def open_private_directory(parent: int, name: str) -> int:
    """Set exact mode through a pinned descriptor for a newly created inode."""
    os.mkdir(name, 0o700, dir_fd=parent)
    pinned = os.open(name, os.O_PATH | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=parent)
    try:
        # O_PATH can open a fresh directory even when the umask gave it mode 000.
        os.chmod(f"/proc/self/fd/{pinned}", 0o700)
        return os.open(".", os.O_RDONLY | os.O_DIRECTORY, dir_fd=pinned)
    finally:
        os.close(pinned)


def open_private_lock(parent: int, name: str) -> int:
    flags = os.O_RDWR | os.O_NOFOLLOW | os.O_NONBLOCK
    try:
        fd = os.open(name, flags | os.O_CREAT | os.O_EXCL, 0o600, dir_fd=parent)
    except FileExistsError:
        return os.open(name, flags, dir_fd=parent)
    try:
        os.fchmod(fd, 0o600)
        return fd
    except OSError:
        os.close(fd)
        raise


def open_state_directory(
    path: Path, *, private_from: int, create_from: int, private_components: tuple[str, ...] = (),
) -> int:
    if not path.is_absolute() or ".." in path.parts:
        raise ProtectedStateError(path, "Use an absolute path without parent traversal.")
    fd = os.open("/", os.O_RDONLY | os.O_DIRECTORY)
    current = Path("/")
    try:
        for index, name in enumerate(path.parts[1:], start=1):
            current /= name
            child = _open_component(current, fd, create=index >= create_from)
            os.close(fd)
            fd = child
            _require_directory_mode(current, os.fstat(fd), private=index >= private_from or name in private_components)
        result, fd = fd, -1
        return result
    finally:
        if fd >= 0:
            os.close(fd)


def _open_component(path: Path, parent: int, *, create: bool) -> int:
    try:
        return os.open(path.name, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=parent)
    except FileNotFoundError:
        if not create:
            raise
        try:
            child = open_private_directory(parent, path.name)
        except FileExistsError:
            return os.open(path.name, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=parent)
        try:
            os.fsync(parent)
        except OSError:
            os.close(child)
            raise
        return child
    except OSError:
        raise ProtectedStateError(path, "Inspect access and use a real directory with a trusted owner.") from None


def _require_directory_mode(path: Path, info: os.stat_result, *, private: bool) -> None:
    uid = os.geteuid()
    mode = stat.S_IMODE(info.st_mode)
    if private:
        if info.st_uid != uid:
            raise ProtectedStateError(path, "Preserve the state and have its ownership reviewed by the operator.")
        if mode != 0o700:
            raise ProtectedStateError(path, "This directory is not private. Review ownership and set its mode to 0700.")
    else:
        if info.st_uid not in {0, uid}:
            raise ProtectedStateError(path, "Use a directory owned by the operator or the system.")
        if mode & 0o022 and not (info.st_uid == 0 and mode & stat.S_ISVTX):
            raise ProtectedStateError(path, "Review this directory and remove group and other write access.")


def inspect_state_directory(
    path: Path, *, private_from: int, files: tuple[str, ...] = (), require_writable_owner: bool = False,
) -> None:
    """Inspect existing entries with no creation or locking."""
    try:
        fd = open_state_directory(path, private_from=private_from, create_from=len(path.parts))
    except FileNotFoundError:
        return
    try:
        if require_writable_owner:
            if os.fstat(fd).st_uid != os.geteuid():
                raise ProtectedStateError(path, "Use a checkout owned by the operator.")
            if not os.access(path, os.W_OK | os.X_OK, effective_ids=True):
                raise ProtectedStateError(path, "Restore owner write and search access to the checkout.")
        for name in files:
            try:
                info = os.stat(name, dir_fd=fd, follow_symlinks=False)
            except FileNotFoundError:
                continue
            if (not stat.S_ISREG(info.st_mode) or info.st_uid != os.geteuid()
                    or stat.S_IMODE(info.st_mode) != 0o600 or info.st_nlink != 1):
                raise ProtectedStateError(
                    path / name, "Preserve the entry for operator review. Protected files require one link and owner-only mode 0600."
                )
    finally:
        os.close(fd)
