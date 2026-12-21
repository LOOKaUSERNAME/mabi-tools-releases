import copy
import importlib.util
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('catalog', ROOT / 'scripts/validate_catalog.py')
catalog = importlib.util.module_from_spec(spec)
spec.loader.exec_module(catalog)
PRODUCT = next(p for p in catalog.read_json(ROOT / 'products.json')['products'] if p['id'] == 'hm')
PATH = ROOT / 'catalog/hm/releases/2026.12.16.1.json'


class ReleaseAvailabilityTests(unittest.TestCase):
    def test_withdrawn_record_preserves_provenance_and_accepts_lower_replacement(self):
        original = catalog.read_json(PATH)
        record = catalog.validate_record(PATH, PRODUCT, 'stable')
        self.assertEqual(record, original)
        self.assertEqual(record['availability']['replacementVersion'], '2026.12.16')
        catalog.main()

    def test_invalid_or_missing_replacements_are_rejected(self):
        record = catalog.read_json(PATH)
        for change in (
            lambda a: a.update(status='available'),
            lambda a: a.update(replacementVersion=record['version']),
            lambda a: a.update(replacementVersion='../2026.12.16'),
            lambda a: a.update(replacementVersion='2026.12.31'),
            lambda a: a.update(replacementReleaseUrl='https://example.com/download'),
        ):
            broken = copy.deepcopy(record)
            change(broken['availability'])
            with self.subTest(availability=broken['availability']), self.assertRaises(ValueError):
                catalog.validate_availability(broken, PRODUCT, 'stable', 'fixture')

    def test_replacement_must_be_available_for_same_product_and_channel(self):
        record = catalog.read_json(PATH)
        replacement = catalog.read_json(ROOT / 'catalog/hm/releases/2026.12.16.json')
        for update in ({'availability': record['availability']}, {'productId': 'cc'},
                       {'channel': 'preview'}, {'status': 'pending-publication'}):
            with self.subTest(update=update), patch.object(catalog, 'read_json', return_value=replacement | update):
                with self.assertRaisesRegex(ValueError, 'replacement must be available'):
                    catalog.validate_availability(record, PRODUCT, 'stable', 'fixture')

    def test_active_hm_channel_cannot_select_withdrawn_record(self):
        channel_path = ROOT / 'channels/hm/stable.json'
        channel = catalog.read_json(channel_path)
        channel['recordUrl'] = f'https://raw.githubusercontent.com/{catalog.REPOSITORY}/main/catalog/hm/releases/2026.12.16.1.json'
        read = catalog.read_json
        with patch.object(catalog, 'read_json', side_effect=lambda p: channel if p == channel_path else read(p)):
            with self.assertRaisesRegex(ValueError, 'withdrawn release cannot be an active'):
                catalog.validate_channel(channel_path, PRODUCT, 'stable')

    def test_cc_feed_generation_cannot_project_withdrawn_record(self):
        record = catalog.read_json(ROOT / 'catalog/cc/releases/2026.12.21.3.json')
        record['availability'] = {'status': 'withdrawn'}
        with self.assertRaisesRegex(ValueError, 'withdrawn release cannot be an active'):
            catalog.cc_feeds_for_record(record)


if __name__ == '__main__':
    unittest.main()
