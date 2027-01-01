"""Verify physical files independently of Git index flags and checkout filters."""
from hashlib import sha1, sha256
import os
from pathlib import Path
import stat


# git --no-replace-objects ls-tree -r -z --full-tree 1780746861b9e09ed3abf4717ee63229a1819a15
LISTING_SHA256 = '6c83abd2c7a043c0d05a472e393349c51fe189e3870e49e69f79f5a5adc6d7e1'
# git --no-replace-objects ls-tree -r -z --full-tree a0b89db716e96b088a1d7405df738a92c02384aa
NATIVE_LISTING_SHA256 = '1c62a436e095596fb479c8bea4bb8a0122c44f986b09bcab5b783fe53968e56f'
_ERROR = 'Source files differ from the reviewed checkout.'


def verify_files(root: Path, listing: str, *, host: str = 'wsl2') -> None:
    # Authenticate the complete list before using any path. This revision
    # contains only regular blobs, all smaller than 300 KiB.
    expected_listing = {'native-linux': NATIVE_LISTING_SHA256, 'wsl2': LISTING_SHA256}[host]
    if sha256(listing.encode()).hexdigest() != expected_listing:
        raise ValueError(_ERROR)
    tracked = set()
    for row in listing.removesuffix('\0').split('\0'):
        metadata, name = row.split('\t')
        mode, kind, expected = metadata.split()
        path = root / name
        if kind != 'blob' or path.resolve(strict=True) != path:
            raise ValueError(_ERROR)
        with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), 'rb') as stream:
            info = os.fstat(stream.fileno())
            if (not stat.S_ISREG(info.st_mode) or info.st_size > 300_000
                    or mode != ('100755' if info.st_mode & stat.S_IXUSR else '100644')):
                raise ValueError(_ERROR)
            content = stream.read(info.st_size + 1)
        # Reproduce Git's existing blob object identifier.
        actual = sha1(b'blob ' + str(info.st_size).encode() + b'\0' + content, usedforsecurity=False)
        if len(content) != info.st_size or actual.hexdigest() != expected:
            raise ValueError(_ERROR)
        tracked.add(path)

    # Ignored Python sources and native extensions can shadow tracked imports.
    for directory, folders, files in (root / 'modules').walk(on_error=_fail):
        if any((directory / item).is_symlink() for item in (*folders, *files)):
            raise ValueError(_ERROR)
        for item in files:
            importable = item.endswith(('.py', '.so', '.pth')) or (
                item.endswith('.pyc') and directory.name != '__pycache__')
            if importable and directory / item not in tracked:
                raise ValueError(_ERROR)


def _fail(error: OSError) -> None:
    raise ValueError(_ERROR) from error
