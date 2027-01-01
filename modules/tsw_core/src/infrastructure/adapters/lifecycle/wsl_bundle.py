"""One reviewed WSL transport artifact, usable for initial preview only."""
from contextlib import contextmanager
from hashlib import sha256
import os
from pathlib import Path
import re
import stat

from tiny_swarm_world.application.ports.lifecycle import LifecycleStateError
from tiny_swarm_world.infrastructure.adapters.lifecycle.product_source import OFFICIAL_REPOSITORY


_SIZE = 11_646_287
_BUNDLE_PATH = re.compile(r'/mnt/[a-z]/.+\.bundle')
_SHA256 = '18f9553db6dcdc8da8f7e6de7252d39f0b836e80f0cd9d5eeb00ddec560cbdf4'
_ERROR = 'WSL preview requires one stable official origin or the exact reviewed source bundle.'


def _origin(installation):
    # Keep the key and NUL so trimming cannot hide whitespace or duplicate values.
    query = ('--null', '--get-regexp', r'^remote\.origin\.url$')
    local = installation._command(('git', 'config', '--local', '--no-includes', *query))
    configured = installation._command(('git', 'config', '--includes', *query))
    effective = installation._command(('git', 'remote', 'get-url', '--all', 'origin'))
    if (not effective or any(c in effective for c in '\r\n\0') or local != configured
            or local != 'remote.origin.url\n' + effective + '\0'):
        raise LifecycleStateError(_ERROR)
    return effective


def require_official_origin(installation):
    if _origin(installation) != OFFICIAL_REPOSITORY:
        raise LifecycleStateError(_ERROR)


def _identity(info):
    if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or info.st_size != _SIZE:
        raise LifecycleStateError(_ERROR)
    return info.st_dev, info.st_ino, info.st_mtime_ns, info.st_ctime_ns


def _verify(path, stream, expected):
    try:
        if (path.resolve(strict=True) != path or _identity(path.lstat()) != expected
                or _identity(os.fstat(stream.fileno())) != expected):
            raise LifecycleStateError(_ERROR)
        stream.seek(0)
        digest = sha256()
        remaining = _SIZE
        while remaining:
            block = stream.read(min(remaining, 1024 * 1024))
            if not block:
                raise LifecycleStateError(_ERROR)
            digest.update(block)
            remaining -= len(block)
        if (stream.read(1) or digest.hexdigest() != _SHA256
                or _identity(os.fstat(stream.fileno())) != expected or _identity(path.lstat()) != expected):
            raise LifecycleStateError(_ERROR)
    except (OSError, RuntimeError):
        raise LifecycleStateError(_ERROR) from None


@contextmanager
def preview_origin(installation, *, allow_bundle=True):
    origin = _origin(installation)
    if origin == OFFICIAL_REPOSITORY:
        yield 'official'
        require_official_origin(installation)
        return
    if not allow_bundle:
        raise LifecycleStateError('Native successor preview requires the official source repository.')
    path = Path(origin)
    try:
        if not _BUNDLE_PATH.fullmatch(origin) or str(path) != origin or path.resolve(strict=True) != path:
            raise LifecycleStateError(_ERROR)
        expected = _identity(path.lstat())
        stream = os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), 'rb')
    except (OSError, RuntimeError):
        raise LifecycleStateError(_ERROR) from None
    with stream:
        _verify(path, stream, expected)
        yield 'verified-wsl-bundle'
        if _origin(installation) != origin:
            raise LifecycleStateError(_ERROR)
        _verify(path, stream, expected)
