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

    def test_legacy_bridges_match_current_verified_release(self):
        catalog.validate_legacy_cc_channels()

    def test_legacy_bridge_rejects_drift_and_false_source_identity(self):
        read = catalog.read_json
        for name in ('stable', 'stable-v2'):
            path = ROOT / f'channels/cc/{name}.json'
            for mutate in (
                lambda f: f['release'].update(version='2026.11.23'),
                lambda f: f['release']['assets'][0].update(sha256='0' * 64),
                lambda f: f['release']['assets'][0].update(size=1),
                lambda f: f['release']['assets'][0].update(downloadUrl='https://example.com/setup.exe'),
                lambda f: f.update(productId='hm'),
                lambda f: f['release'].update(source={'repository': 'LOOKaUSERNAME/mabi-tools-channel-checker'}),
            ):
                feed = read(path)
                mutate(feed)
                with self.subTest(name=name), patch.object(
                    catalog, 'read_json', side_effect=lambda p: feed if p == path else read(p)
                ):
                    with self.assertRaisesRegex(ValueError, 'legacy bridge does not match'):
                        catalog.validate_legacy_cc_channels()

    def test_json_comparison_preserves_scalar_types(self):
        self.assertTrue(catalog.json_equal({'b': [1, None], 'a': True},
                                           {'a': True, 'b': [1, None]}))
        for actual in (True, 1.0, '1', None, [1]):
            with self.subTest(actual=actual):
                self.assertFalse(catalog.json_equal(actual, 1))
        self.assertFalse(catalog.json_equal({'value': [1.0]}, {'value': [1]}))

    def test_all_cc_feeds_reject_coerced_json_types(self):
        read = catalog.read_json
        for name in ('native-stable-v1', 'stable', 'stable-v2'):
            path = ROOT / f'channels/cc/{name}.json'
            for mutate in (
                lambda f: f.update(schemaVersion=True),
                lambda f: f.update(schemaVersion=1.0),
                lambda f: f['release']['assets'][0].update(
                    size=float(f['release']['assets'][0]['size'])),
                lambda f: f['release']['assets'][0].update(size=True),
                lambda f: f.update(release=[]),
            ):
                feed = read(path)
                mutate(feed)
                with self.subTest(name=name), patch.object(
                    catalog, 'read_json', side_effect=lambda p: feed if p == path else read(p)
                ):
                    with self.assertRaises(ValueError):
                        catalog.validate_legacy_cc_channels()

    def test_catalogue_rejects_boolean_and_floating_point_integers(self):
        for mutate in (
            lambda r: r.update(schemaVersion=True),
            lambda r: r.update(schemaVersion=1.0),
            lambda r: r['assets'][0].update(assetId=True),
            lambda r: r['assets'][0].update(assetId=1.0),
            lambda r: r['assets'][0].update(size=True),
            lambda r: r['assets'][0].update(size=float(r['assets'][0]['size'])),
        ):
            record = catalog.read_json(PATH)
            mutate(record)
            with patch.object(catalog, 'read_json', return_value=record):
                with self.assertRaises(ValueError):
                    catalog.validate_record(PATH, PRODUCT, 'stable')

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
