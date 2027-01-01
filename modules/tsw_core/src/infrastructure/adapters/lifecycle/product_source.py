"""Official public release resolution. Preview performs bounded reads only."""
import hashlib
import re
import tomllib

import requests

from tiny_swarm_world.application.ports.lifecycle import LifecycleStateError
from tiny_swarm_world.domain.lifecycle.models import ProductIdentity
from tiny_swarm_world.domain.lifecycle.product_upgrade import (
    NATIVE_SOURCE, PRODUCT_UPGRADE_TARGETS, RC6_RELEASES, ProductRelease, WSL_BETA_SOURCE, successor_source,
)
from tiny_swarm_world.infrastructure.adapters.lifecycle.release_policy import release_policy, reviewed_successors
from tiny_swarm_world.infrastructure.adapters.lifecycle.product_layout import configuration_member

OFFICIAL_REPOSITORY = 'https://github.com/MatthiasBurger-Coder/Tiny-Swarm-World.git'
API = 'https://api.github.com/repos/MatthiasBurger-Coder/Tiny-Swarm-World'
RAW = 'https://raw.githubusercontent.com/MatthiasBurger-Coder/Tiny-Swarm-World'


_REVIEWED_INFRA = {
    NATIVE_SOURCE.product.revision: '495612ea5b40eceda47446567a1917c4bd84bc9d',
    WSL_BETA_SOURCE.product.revision: 'c4d9425787e505a689db4ba06f5e1b670d7ba9be',
}


class OfficialProductSource:
    def _get(self, url):
        try:
            response = requests.get(url, timeout=(5, 30), allow_redirects=False)
            response.raise_for_status()
            if response.status_code != 200 or len(response.content) > 4 * 1024 * 1024:
                raise ValueError
            return response
        except (requests.RequestException, ValueError):
            raise LifecycleStateError('Official release unavailable; publishing a release is a separate operation.') from None

    def resolve(self, target, *, host='wsl2'):
        document = release_policy()
        successor = reviewed_successors(document, native=host == 'native-linux').preview(target)
        if successor is None and target not in PRODUCT_UPGRADE_TARGETS:
            raise LifecycleStateError('Unsupported product target. Downgrade is unsupported.')
        policy = document['historical']
        rc6 = target in RC6_RELEASES
        try:
            release = self._get(API + '/releases/tags/' + target).json()
            if release['draft'] or (release['prerelease'] and not rc6 and successor is None) or release['tag_name'] != target:
                raise ValueError
            if successor and (release['draft'] is not False or not release.get('published_at')
                              or release['target_commitish'] != successor.product.revision):
                raise ValueError
            reference = self._get(API + '/git/ref/tags/' + target).json()['object']
            if reference['type'] == 'tag':
                reference = self._get(API + '/git/tags/' + reference['sha']).json()['object']
            revision = reference['sha']
            expected_revision = release['target_commitish'] if rc6 else policy['target_revision']
            if successor:
                expected_revision = successor.product.revision
            if reference['type'] != 'commit' or re.fullmatch('[0-9a-f]{40}', revision) is None or revision != expected_revision:
                raise ValueError
            base = RAW + '/' + revision + '/'
            project = tomllib.loads(self._get(base + 'pyproject.toml').text)['project']
            lock = self._get(base + 'requirements.lock').content
            source_revision = policy['target_revision' if rc6 else 'source_revision']
            if successor:
                source_revision = successor_source(host).product.revision
            comparison = self._get(API + '/compare/' + source_revision + '...' + revision).json()
            if comparison['status'] != 'ahead':
                raise ValueError
            if successor is None and project['version'] != (target if rc6 else policy['target_package_version']):
                raise ValueError
            configuration = self._configuration_changes(revision, source_revision=source_revision, relocate=rc6)
            if successor:
                if (comparison['merge_base_commit']['sha'] != source_revision or configuration
                        or project['version'] != successor.package_version
                        or 'sha256:' + hashlib.sha256(lock).hexdigest() != successor.product.dependency_lock):
                    raise ValueError
                return successor, ()
            return ProductRelease(product=ProductIdentity(release=target, revision=revision,
                dependency_lock='sha256:' + hashlib.sha256(lock).hexdigest()), package_version=project['version']), configuration
        except LifecycleStateError:
            raise
        except (ValueError, KeyError, TypeError):
            raise LifecycleStateError('Official release metadata, migration policy or ancestry is unsupported; inspect release evidence.') from None

    def _configuration_changes(self, revision, *, source_revision, relocate=False):
        trees = []
        for commit in (source_revision, revision):
            payload = self._get(API + '/git/trees/' + commit + '?recursive=1').json()
            if payload['truncated']:
                raise ValueError
            if source_revision in _REVIEWED_INFRA:
                root = 'modules/tsw_core/infra'
                subtrees = [(row['type'], row['mode'], row['sha']) for row in payload['tree'] if row['path'] == root]
                if (subtrees != [('tree', '040000', _REVIEWED_INFRA[source_revision])]
                        or any(row['path'].startswith(root + '/') and row['type'] not in {'tree', 'blob'}
                               for row in payload['tree'])):
                    raise ValueError('Unreviewed infrastructure subtree.')
            entries = {item['path']: item for item in payload['tree']
                       if item['path'].startswith(('infra/', 'modules/tsw_core/infra/')) and item['type'] == 'blob'}
            if any(item['mode'] == '120000' for item in entries.values()):
                raise ValueError
            trees.append(entries)
        before, after = trees
        if source_revision in _REVIEWED_INFRA:
            if not before or not all(path.startswith('modules/tsw_core/infra/') for path in before):
                raise ValueError('Missing physical infrastructure tree.')
        if relocate:
            return self._relocated_changes(before, after)
        if set(before) - set(after):
            raise ValueError('Configuration removal needs a separately admitted migration.')
        return tuple(sorted(name for name, item in after.items() if before.get(name) != item))

    @staticmethod
    def _relocated_changes(before, after):
        legacy_prefix = 'infra/'
        physical_prefix = 'modules/tsw_core/infra/'
        if (not before or not after or not all(path.startswith(legacy_prefix) for path in before)
                or not all(path.startswith(physical_prefix) for path in after)):
            raise ValueError('Unexpected source or target infrastructure layout.')
        original = {configuration_member(path): (item['sha'], item['mode']) for path, item in before.items()}
        installed = {configuration_member(path): (item['sha'], item['mode']) for path, item in after.items()}
        if original.keys() - installed.keys():
            raise ValueError('Infrastructure members cannot be removed by layout migration.')
        return tuple(sorted(path for path in after
                            if installed[configuration_member(path)] != original.get(configuration_member(path))))
