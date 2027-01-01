"""Read-only W09 pin preflight. This never grants a catalog transition."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import re
from typing import Any
from urllib.parse import urlsplit

import requests

from tiny_swarm_world.application.ports.lifecycle import LifecycleStateError
from tiny_swarm_world.infrastructure.adapters.lifecycle.catalog import NativeComponentCatalog

ROOT = Path(__file__).resolve().parents[5]
# Independently reviewed index roots from lcm-w09-transition-proposal.md.
# The runtime catalog supplies the child digests. The API has no index.
ROOTS = {
    ('traefik', 'v3.7.4'): 'fcdef599e6259359833dd2e1d49f9e964f66825d69bd3dd468f51102ce013d03',
    ('traefik', 'v3.7.5'): 'e4d98158c01ad752fc1071d4e9573788747230d902cdde00a772516e692d07c9',
    ('swaggerapi/swagger-ui', 'v5.32.6'): '135a9ced4005a947bbb1757bc509309d88519d985aa0f5616f4fdfab1eba6ff6',
    ('swaggerapi/swagger-ui', 'v5.32.7'): 'd00080cdd83b77241a65f89eb5d3af000c1bd1bd4b0d1ee78cb5ad8b0b549563',
    ('swaggerapi/swagger-editor', 'v5.6.2-unprivileged'): '12ea42bbfb9e3ef2d3d0cf56d527feed3287970539c5abf4e9911fc97550fd7e',
    ('nginx', '1.29.8-alpine'): '5616878291a2eed594aee8db4dade5878cf7edcb475e59193904b198d9b830de',
    ('danielgtaylor/apisprout', ''): '6c07143937e57095d8478efc8ab7eab52b44e67c7673285f8c0a2bf4a7b137ad',
}
ACCEPT = ', '.join(('application/vnd.oci.image.index.v1+json',
                    'application/vnd.docker.distribution.manifest.list.v2+json',
                    'application/vnd.oci.image.manifest.v1+json',
                    'application/vnd.docker.distribution.manifest.v2+json'))
LIMIT = 4 * 1024 * 1024


def require(condition: bool, reason: str) -> None:
    if not condition:
        raise ValueError(reason)


def catalog_pins() -> dict[tuple[str, str], str]:
    catalog = NativeComponentCatalog(ROOT).load()
    result = {}
    for service_id, target_id, component, before, after in (
        ('swagger', 'swagger-ui-5-32-7', 'swagger-ui', 'v5.32.6', 'v5.32.7'),
        ('traefik', 'traefik-3-7-5', 'traefik', 'v3.7.4', 'v3.7.5'),
    ):
        service, = (item for item in catalog.services if item.service_id == service_id)
        transition, = (item for item in service.update_transitions if item.target_id == target_id)
        target, = (item for item in service.update_targets if item.target_id == target_id)
        source = transition.source_versions
        require(source.keys() == target.versions.keys() and
                {name for name in source if source[name] != target.versions[name]} == {component}, 'bundle')
        for versions, tag in ((source, before), (target.versions, after)):
            for name, identity in versions.items():
                ref = (identity.image_repository or '', tag if name == component else
                       {'swagger-editor': 'v5.6.2-unprivileged', 'swagger-api': '', 'swagger-nginx': '1.29.8-alpine'}[name])
                digest = identity.image_digest or ''
                require(ref in ROOTS and bool(re.fullmatch('sha256:[0-9a-f]{64}', digest)), 'pin')
                result[ref] = digest
    require(result.keys() == ROOTS.keys(), 'catalog')
    return result


def read_json(response: requests.Response, expected: str | None = None, *, manifest: bool = False) -> dict[str, Any]:
    require(response.status_code == 200 and response.headers.get('Content-Encoding', 'identity') == 'identity', 'response')
    raw = bytearray()
    for chunk in response.iter_content(chunk_size=65536):
        raw.extend(chunk)
        require(len(raw) <= LIMIT, 'size')
    if expected is not None:
        require('sha256:' + hashlib.sha256(raw).hexdigest() == expected, 'digest')
        if manifest:
            require(response.headers.get('Docker-Content-Digest') == expected, 'registry-digest')
    data = json.loads(raw)
    require(isinstance(data, dict), 'format')
    return data


def fetch(session: requests.Session, repo: str, token: str, reference: str, expected: str,
          *, blob: bool = False) -> dict[str, Any]:
    kind = 'blobs' if blob else 'manifests'
    url = f'https://registry-1.docker.io/v2/{repo}/{kind}/{reference}'
    headers = {'Authorization': 'Bearer ' + token, 'Accept': ACCEPT}
    with session.get(url, headers=headers, allow_redirects=False, stream=True, timeout=(5, 15)) as response:
        if not blob or response.status_code not in (302, 307):
            return read_json(response, expected, manifest=not blob)
        location = response.headers['Location']
    # Signed blob downloads never receive the bearer token.
    parsed = urlsplit(location)
    require(parsed.scheme == 'https' and bool(re.fullmatch(
        r'production\.(?:cloudflare|cloudfront)\.docker\.com|docker-images-prod\.[a-z0-9]+\.r2\.cloudflarestorage\.com',
        parsed.netloc)), 'cdn')
    with session.get(location, allow_redirects=False, stream=True, timeout=(5, 15)) as response:
        return read_json(response, expected)


def verify(session: requests.Session, ref: tuple[str, str], child: str) -> dict[str, str]:
    image, tag = ref
    root = 'sha256:' + ROOTS[ref]
    repo = image if '/' in image else 'library/' + image
    params = {'service': 'registry.docker.io', 'scope': f'repository:{repo}:pull'}
    with session.get('https://auth.docker.io/token', params=params, allow_redirects=False, stream=True,
                     timeout=(5, 15)) as response:
        token = read_json(response)['token']
    require(isinstance(token, str) and bool(token), 'token')
    if tag:
        index = fetch(session, repo, token, tag, root)
        matches = [item['digest'] for item in index['manifests']
                   if item['platform']['os'] == 'linux' and item['platform']['architecture'] == 'amd64']
        require(matches == [child], 'index')
    else:
        require(child == root, 'single-manifest')
    manifest = fetch(session, repo, token, child, child)
    digest = manifest['config']['digest']
    require(bool(re.fullmatch('sha256:[0-9a-f]{64}', digest)), 'config')
    config = fetch(session, repo, token, digest, digest, blob=True)
    require(config['os'] == 'linux' and config['architecture'] == 'amd64', 'platform')
    return {'repository': image, 'tag': tag, 'root': root, 'linux_amd64': child, 'config': digest}


def main() -> int:
    receipts = []
    image = 'catalog'
    try:
        with requests.Session() as session:
            session.trust_env = False
            session.headers['Accept-Encoding'] = 'identity'
            for ref, child in catalog_pins().items():
                image = ref[0]
                receipts.append(verify(session, ref, child))
    except (LifecycleStateError, OSError, ValueError, TypeError, KeyError, RecursionError, requests.RequestException):
        print(json.dumps({'status': 'unverified', 'at': image, 'verified': receipts}))
        return 1
    print(json.dumps({'status': 'verified', 'verified': receipts}))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
