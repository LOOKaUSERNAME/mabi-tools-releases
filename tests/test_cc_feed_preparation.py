"""Exercise CC feed preparation in disposable catalogue copies.

These tests never write to the real working feeds or use the network. Existing
published records supply realistic hashes and provenance; pending metadata is
synthetic and confined to the temporary copy.
"""

import contextlib
import importlib.util
import io
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
try:
    spec = importlib.util.spec_from_file_location('prepare_cc_feeds', ROOT / 'scripts/prepare_cc_feeds.py')
    feeds = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(feeds)
finally:
    sys.path.pop(0)


class FeedPreparationTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        for directory in ('catalog', 'channels'):
            shutil.copytree(ROOT / directory, self.root / directory)
        shutil.copy2(ROOT / 'products.json', self.root / 'products.json')
        root_patch = patch.object(feeds.catalogue, 'ROOT', self.root)
        root_patch.start()
        self.addCleanup(root_patch.stop)
        output = contextlib.redirect_stdout(io.StringIO())
        output.__enter__()
        self.addCleanup(output.__exit__, None, None, None)

    def snapshot(self, directory='channels'):
        return {p.relative_to(self.root): p.read_bytes()
                for p in (self.root / directory).rglob('*.json')}

    def test_one_record_generates_all_routes_and_leaves_hm_unchanged(self):
        original_hm = self.snapshot('channels/hm')
        original_catalogue = self.snapshot('catalog')
        feeds.prepare('2026.11.26')
        for name in ('native-stable-v1', 'stable', 'stable-v2'):
            document = feeds.catalogue.read_json(self.root / f'channels/cc/{name}.json')
            self.assertEqual(document['release']['version'], '2026.11.26')
        oldest = feeds.catalogue.read_json(self.root / 'channels/cc/stable.json')
        self.assertNotIn('source', oldest['release'])
        newer = feeds.catalogue.read_json(self.root / 'channels/cc/stable-v2.json')
        self.assertEqual(newer['release']['source']['repository'], 'LOOKaUSERNAME/mabi-tools-cc')
        self.assertEqual(original_hm, self.snapshot('channels/hm'))
        self.assertEqual(original_catalogue, self.snapshot('catalog'))
        before = self.snapshot()
        feeds.prepare('2026.11.26')
        self.assertEqual(before, self.snapshot())

    def test_check_is_read_only_and_rejects_stale_route(self):
        feeds.prepare('2026.12.15.3')
        with patch.object(feeds, 'replace_file', side_effect=AssertionError('unexpected write')):
            feeds.prepare('2026.12.15.3', check=True)
            with self.assertRaisesRegex(ValueError, 'regenerate CC feeds'):
                feeds.prepare('2026.11.26', check=True)

    def test_write_failure_restores_all_previous_feed_bytes(self):
        previous = self.snapshot()
        replace = feeds.replace_file
        calls = 0

        def fail_second(path, data):
            nonlocal calls
            calls += 1
            if calls == 2:
                raise OSError('injected second-feed write failure')
            replace(path, data)

        with patch.object(feeds, 'replace_file', side_effect=fail_second):
            with self.assertRaisesRegex(OSError, 'injected'):
                feeds.prepare('2026.11.26')
        self.assertEqual(previous, self.snapshot())
        self.assertEqual(list((self.root / 'channels/cc').glob('.cc-feed-*')), [])

    def test_final_validation_failure_restores_feeds(self):
        previous = self.snapshot()
        with patch.object(feeds.catalogue, 'main', side_effect=ValueError('injected invalid catalogue')):
            with self.assertRaisesRegex(ValueError, 'injected'):
                feeds.prepare('2026.11.26')
        self.assertEqual(previous, self.snapshot())

    def test_pending_candidate_requires_explicit_local_review_flag(self):
        path = self.root / 'catalog/cc/releases/2026.12.15.3.json'
        record = feeds.catalogue.read_json(path)
        record.update(status='pending-publication', publishedAt=None, replacementVerifiedAt=None)
        record['source']['publishedAt'] = None
        record['updaterPolicy']['activation'] = 'pending-publication'
        for asset in record['assets']:
            # Pending packages retain publication metadata for an existing preview.
            if asset['role'] in ('installer', 'portable'):
                asset.update(assetId=None, uploadedAt=None, updatedAt=None)
        path.write_text(json.dumps(record), encoding='utf-8')
        previous = self.snapshot()
        with self.assertRaisesRegex(ValueError, 'publication required'):
            feeds.prepare('2026.12.15.3')
        self.assertEqual(previous, self.snapshot())
        feeds.prepare('2026.12.15.3', allow_pending=True)
        feeds.prepare('2026.12.15.3', allow_pending=True, check=True)
        with self.assertRaisesRegex(ValueError, 'publication required'):
            feeds.prepare('2026.12.15.3', check=True)


if __name__ == '__main__':
    unittest.main()
