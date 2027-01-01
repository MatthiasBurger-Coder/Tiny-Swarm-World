"""Read the management package alone. Publication replaces the reviewed checkout."""
import hashlib
from importlib.resources import files
import json
import os
from pathlib import Path
from typing import Literal

from tiny_swarm_world.application.ports.lifecycle import LifecycleStateError
from tiny_swarm_world.domain.lifecycle.models import Contract, Digest, Identifier, ProductIdentity, Revision
from tiny_swarm_world.domain.lifecycle.product_upgrade import (
    ProductRelease, Successors,
)


class Publication(Contract):
    tag: Identifier
    revision: Revision
    dependency_lock: Digest
    package_version: Identifier
    readers: list[int]
    native_linux: Literal['none', 'preview', 'execute'] = 'none'
    wsl2: Literal['none', 'preview', 'execute']
    windows: Literal['none', 'preview', 'execute']


def _parse_successors(document, *, platform):
    targets, grants = [], {}
    for row in document['wsl_successors']:
        entry = Publication.model_validate(row)
        if (entry.readers not in ([2], [1, 2])
                or entry.windows == 'execute' and entry.wsl2 != 'execute'
                or entry.wsl2 == 'none' and (entry.windows != 'none' or entry.native_linux == 'none')):
            raise ValueError('Unsupported successor grant.')
        target = ProductRelease(
            product=ProductIdentity(release=entry.tag, revision=entry.revision, dependency_lock=entry.dependency_lock),
            package_version=entry.package_version, supported_manifest_schemas=tuple(entry.readers))
        targets.append(target)
        grants[entry.revision] = getattr(entry, platform)
    legacy = document['historical']
    result = Successors(source_revision=legacy['source_revision'], target_revision=legacy['target_revision'],
                        host='native-linux' if platform == 'native_linux' else 'wsl2', targets=tuple(targets))
    # Reject duplicates and invalid pins even across disjoint platform grants.
    for target in targets:
        result.preview(target.product.release)
    return result.model_copy(update={
        'targets': tuple(item for item in targets if grants[item.product.revision] != 'none'),
        'executable': tuple(pin for pin, grant in grants.items() if grant == 'execute')})


def reviewed_successors(document=None, *, windows=False, native=False):
    if windows and native:
        raise LifecycleStateError('Windows handoff requires a WSL2 installation.')
    platform = 'native_linux' if native else 'windows' if windows else 'wsl2'
    return _parse_successors(release_policy() if document is None else document, platform=platform)


def installation_successors(host):
    return reviewed_successors(native=host == 'native-linux', windows=bool(os.environ.get('TSW_WSL_MANAGEMENT_REVISION')))


def wsl_successor(tag):
    return reviewed_successors().preview(tag)


def executable_wsl_successor(tag):
    return reviewed_successors().execution(tag)


def _unique_fields(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError('Duplicate release policy field.')
    return result


def _read_asset(name):
    asset = files('tsw_core')
    if not isinstance(asset, Path) or asset.is_symlink():
        raise ValueError('Expected a physical core package.')
    for part in name.split('/'):
        asset = asset.joinpath(part)
        if asset.is_symlink():
            raise ValueError('Linked policy file.')
    if not asset.is_file():
        raise ValueError('Missing or nonregular policy.')
    with asset.open('rb') as stream:
        raw = stream.read(16385)
    if len(raw) > 16384:
        raise ValueError('Oversized policy.')
    return raw


def _read_bytes():
    return _read_asset('src/product-successors.json')


def release_policy():
    """Validate both controller assets before any network request."""
    try:
        # The historical file belongs to the immutable WSL infrastructure tree.
        historical = _read_asset('infra/config/product-releases.json').replace(b'\r\n', b'\n')
        if hashlib.sha256(historical).hexdigest() != 'a28eefd118cc00180d691918a27431176fd42d433017b810e3110a31cb631bb3':
            raise ValueError
        policy = json.loads(_read_bytes().decode('utf-8'), object_pairs_hook=_unique_fields)
        if (type(policy) is not dict or set(policy) != {'schema_version', 'wsl_successors'}
                or type(policy['schema_version']) is not int or policy['schema_version'] != 2
                or not isinstance(policy['wsl_successors'], list)):
            raise ValueError
        policy['historical'] = json.loads(historical)
        _parse_successors(policy, platform='wsl2')
        return policy
    except (OSError, ValueError, RecursionError, ModuleNotFoundError):
        raise LifecycleStateError('Release policy unavailable or invalid. Preserve the installation and journal.') from None
