import copy
import importlib.util
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('catalog', ROOT / 'scripts/validate_catalog.py')
catalog = importlib.util.module_from_spec(spec)
spec.loader.exec_module(catalog)
PATH = ROOT / 'catalog/cc/releases/2026.11.26.json'
FEED = ROOT / 'channels/cc/native-stable-v1.json'
PRODUCT = next(p for p in catalog.read_json(ROOT / 'products.json')['products'] if p['id'] == 'cc')


class ChannelCheckerReleaseTests(unittest.TestCase):
    def test_staged_record_and_matching_native_feed(self):
        catalog.validate_record(PATH, PRODUCT, 'stable', allow_pending=True)
        catalog.validate_channel(FEED, PRODUCT, 'stable', allow_pending=True)

    def test_pending_record_is_not_publishable(self):
        record = catalog.read_json(PATH)
        record.update(status='pending-publication', publishedAt=None, replacementVerifiedAt=None)
        with patch.object(catalog, 'read_json', return_value=record):
            with self.assertRaisesRegex(ValueError, 'publication required'):
                catalog.validate_record(PATH, PRODUCT, 'stable')

    def test_published_record_requires_observed_upload_metadata(self):
        record = catalog.read_json(PATH)
        record.update(status='published', publishedAt='2026-11-26T12:00:00Z', replacementVerifiedAt='2026-11-26T12:00:00Z')
        record['source']['publishedAt'] = '2026-11-26T12:00:00Z'
        record['updaterPolicy']['activation'] = 'published'
        record['verification']['cleanWindowsGuest'] = {'result': 'PASS'}
        # Synthetic publication values are confined to this regression fixture.
        for index, asset in enumerate(record['assets'], 1):
            asset.update(assetId=index, uploadedAt='2026-11-26T12:00:00Z', updatedAt='2026-11-26T12:00:00Z')
        with patch.object(catalog, 'read_json', return_value=record):
            catalog.validate_record(PATH, PRODUCT, 'stable')
        for key in ('assetId', 'uploadedAt', 'updatedAt'):
            broken = copy.deepcopy(record)
            broken['assets'][0][key] = None
            with patch.object(catalog, 'read_json', return_value=broken):
                with self.assertRaises(ValueError):
                    catalog.validate_record(PATH, PRODUCT, 'stable')

    def test_rejects_incomplete_provenance_and_incompatible_assets(self):
        original = catalog.read_json(PATH)
        for mutate in (
            lambda r: r['source'].update(tagObject='unknown'),
            lambda r: r['build'].update(sourceCommit='f' * 40),
            lambda r: r['assets'][0].update(downloadUrl='https://example.com/file.zip'),
            lambda r: r['assets'][0].update(name='channel-checker.zip'),
            lambda r: r['assets'][0].update(size=0),
            lambda r: r['assets'].pop(0),
            lambda r: r['assets'].append(None),
            lambda r: r['updaterPolicy'].update(enabled=False),
            lambda r: r['updaterPolicy'].update(feedUrl=catalog.NATIVE_FEED_URL.replace('native-stable-v1', 'stable')),
        ):
            record = copy.deepcopy(original)
            mutate(record)
            with patch.object(catalog, 'read_json', return_value=record):
                with self.assertRaises(ValueError):
                    catalog.validate_record(PATH, PRODUCT, 'stable', allow_pending=True)

    def test_feed_identity_source_and_both_assets_must_match(self):
        read = catalog.read_json
        for mutate in (
            lambda f: f.update(feedId='legacy-cc'),
            lambda f: f.update(productId='hm'),
            lambda f: f.update(installerAppId='{00000000-0000-0000-0000-000000000000}'),
            lambda f: f['release']['source'].update(commit='a' * 40),
            lambda f: f['release']['source'].update(tagObject='b' * 40),
            lambda f: f['release']['assets'][0].update(sha256='0' * 64),
            lambda f: f['release']['assets'][1].update(size=1),
        ):
            feed = read(FEED)
            mutate(feed)
            with patch.object(catalog, 'read_json', side_effect=lambda p: feed if p == FEED else read(p)):
                with self.assertRaisesRegex(ValueError, 'native feed does not match'):
                    catalog.validate_channel(FEED, PRODUCT, 'stable', allow_pending=True)

    def test_legacy_feed_cannot_be_registered(self):
        read = catalog.read_json
        def wrong_feed(path):
            document = read(path)
            if path == ROOT / 'products.json':
                next(p for p in document['products'] if p['id'] == 'cc')['channels'] = {'stable': catalog.NATIVE_FEED_URL.replace('native-stable-v1', 'stable')}
            return document
        with patch.object(catalog, 'read_json', side_effect=wrong_feed):
            with self.assertRaisesRegex(ValueError, 'separate native feed'):
                catalog.main(allow_pending=True)


if __name__ == '__main__':
    unittest.main()
