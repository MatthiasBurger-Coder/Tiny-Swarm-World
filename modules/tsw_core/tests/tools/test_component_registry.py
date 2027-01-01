"""Exercise the fixed RegistryV2 preflight without contacting Docker Hub."""
from contextlib import redirect_stdout
import hashlib
from io import StringIO
import json
import unittest
from unittest.mock import MagicMock, patch

import requests

from modules.tsw_core.tools.linux.qualification import component_registry as registry


def response(payload, *, status=200, location=None):
    raw = json.dumps(payload).encode('utf-8')
    result = MagicMock(status_code=status)
    result.__enter__.return_value = result
    result.iter_content.return_value = [raw]
    result.headers = {'Docker-Content-Digest': 'sha256:' + hashlib.sha256(raw).hexdigest()}
    if location:
        result.headers['Location'] = location
    return result


class RegistryPreflightTests(unittest.TestCase):
    def test_exact_catalog_uses_all_reviewed_roots_and_the_single_manifest(self):
        pins = registry.catalog_pins()
        self.assertEqual(len(pins), 7)
        self.assertEqual(sum(bool(tag) for _, tag in pins), 6)
        api = ('danielgtaylor/apisprout', '')
        self.assertEqual(pins[api], 'sha256:' + registry.ROOTS[api])

    def test_verified_manifest_requires_matching_header_bytes_and_limit(self):
        manifest = response({'schemaVersion': 2})
        digest = manifest.headers.pop('Docker-Content-Digest')
        with self.assertRaisesRegex(ValueError, 'registry-digest'):
            registry.read_json(manifest, digest, manifest=True)
        with self.assertRaisesRegex(ValueError, 'digest'):
            registry.read_json(manifest, 'sha256:' + '0' * 64)
        with patch.object(registry, 'LIMIT', 5), self.assertRaisesRegex(ValueError, 'size'):
            registry.read_json(manifest, digest)

    def test_only_approved_blob_redirect_and_no_forwarded_bearer(self):
        session = MagicMock()
        for bad in ('http://production.cloudflare.docker.com/path',
                    'https://production.cloudflare.docker.com.invalid/path',
                    'https://production.cloudflare.docker.com@other.invalid/path'):
            session.get.return_value = response({}, status=307, location=bad)
            with self.assertRaisesRegex(ValueError, 'cdn'):
                registry.fetch(session, 'repo', 'secret', 'config', 'digest', blob=True)
        config = response({'os': 'linux'})
        session.get.side_effect = [response({}, status=307, location='https://production.cloudflare.docker.com/path'), config]
        digest = config.headers['Docker-Content-Digest']
        self.assertEqual(registry.fetch(session, 'repo', 'secret', digest, digest, blob=True), {'os': 'linux'})
        self.assertNotIn('headers', session.get.call_args.kwargs)

    def test_index_manifest_and_config_must_agree(self):
        session = MagicMock()
        ref = ('swaggerapi/swagger-ui', 'v5.32.6')
        for arch in ('amd64', 'arm64'):
            config = response({'os': 'linux', 'architecture': arch})
            manifest = response({'config': {'digest': config.headers['Docker-Content-Digest']}})
            child = manifest.headers['Docker-Content-Digest']
            index = response({'manifests': [{'platform': {'os': 'linux', 'architecture': 'amd64'}, 'digest': child}]})
            session.get.side_effect = [response({'token': 'secret'}), index, manifest, config]
            with patch.dict(registry.ROOTS, {ref: index.headers['Docker-Content-Digest'][7:]}):
                if arch == 'amd64':
                    result = registry.verify(session, ref, child)
                    self.assertEqual(result['linux_amd64'], child)
                    self.assertNotIn('secret', json.dumps(result))
                else:
                    with self.assertRaisesRegex(ValueError, 'platform'):
                        registry.verify(session, ref, child)

    def test_offline_report_redacts_transport_error(self):
        captured = StringIO()
        with patch.object(registry, 'verify', side_effect=requests.ConnectionError('sensitive-url')), redirect_stdout(captured):
            self.assertEqual(registry.main(), 1)
        self.assertEqual(json.loads(captured.getvalue())['status'], 'unverified')
        self.assertNotIn('sensitive-url', captured.getvalue())
