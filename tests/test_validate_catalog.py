"""Product boundaries and source provenance for the public binary catalogue."""

from __future__ import annotations

from contextlib import redirect_stdout
import copy
import importlib.util
import io
import json
from pathlib import Path
import tempfile
import unittest


SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "validate_catalog.py"
SPEC = importlib.util.spec_from_file_location("validate_catalog", SCRIPT)
assert SPEC is not None and SPEC.loader is not None
catalog = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(catalog)
VERSION = "2026.11.22"


def product(product_id: str) -> dict:
    repository = f"mabi-tools-{product_id}"
    return {
        "id": product_id,
        "name": f"MabiTools {product_id}",
        "sourceRepository": f"https://github.com/LOOKaUSERNAME/{repository}",
        "versioning": "commit-utc-calver",
        "releaseAssetPolicy": catalog.PRODUCT_ASSET_POLICIES[product_id],
        "channels": {
            "stable": f"https://raw.githubusercontent.com/{catalog.REPOSITORY}/main/channels/{product_id}/{catalog.channel_filename(product_id, 'stable')}"
        },
    }


def assets(product_id: str) -> list[dict]:
    return [
        {
            "role": role,
            "name": name,
            "size": 123,
            "sha256": "a" * 64,
            "downloadUrl": f"https://github.com/{catalog.REPOSITORY}/releases/download/{product_id}-v{VERSION}/{name}",
        }
        for role, name in catalog.expected_assets(product(product_id), VERSION).items()
    ]


class CatalogAssetTests(unittest.TestCase):
    def validate(self, product_id: str, value: list[dict], override: dict | None = None) -> None:
        catalog.validate_assets(value, f"{product_id}-v{VERSION}", "test", override or product(product_id), VERSION)

    def test_existing_hotkey_manager_still_requires_exactly_one_installer(self) -> None:
        self.validate("hm", assets("hm"))
        for value in ([], assets("hm") + assets("cc"), [assets("cc")[0]]):
            with self.subTest(value=value), self.assertRaises(ValueError):
                self.validate("hm", value)

    def test_channel_checker_requires_only_installer_and_portable(self) -> None:
        self.validate("cc", assets("cc"))
        self.assertEqual({asset["role"] for asset in assets("cc")}, {"installer", "portable"})
        for missing in range(2):
            with self.subTest(missing=missing), self.assertRaises(ValueError):
                self.validate("cc", [asset for index, asset in enumerate(assets("cc")) if index != missing])
        checksums = {
            "role": "checksums", "name": "SHA256SUMS.txt", "size": 123, "sha256": "b" * 64,
            "downloadUrl": f"https://github.com/{catalog.REPOSITORY}/releases/download/cc-v{VERSION}/SHA256SUMS.txt",
        }
        with self.assertRaises(ValueError):
            self.validate("cc", assets("cc") + [checksums])

    def test_source_wrong_version_and_path_assets_are_rejected(self) -> None:
        for filename in (
            "ChannelChecker.cs",
            "MabiTools-Channel-Checker-source.zip",
            "MabiTools-Channel-Checker-2026.11.21-win-x64.zip",
            "../MabiTools-Channel-Checker-2026.11.22-win-x64.zip",
        ):
            value = assets("cc")
            value[1]["name"] = filename
            with self.subTest(filename=filename), self.assertRaises(ValueError):
                self.validate("cc", value)

    def test_duplicate_roles_and_wrong_download_hosts_are_rejected(self) -> None:
        duplicate = assets("cc")
        duplicate[1] = copy.deepcopy(duplicate[0])
        wrong_host = assets("cc")
        wrong_host[0]["downloadUrl"] = "https://example.com/app.exe"
        for value in (duplicate, wrong_host):
            with self.subTest(value=value), self.assertRaises(ValueError):
                self.validate("cc", value)

    def test_asset_policy_cannot_weaken_either_product_boundary(self) -> None:
        for product_id in ("hm", "cc"):
            changed_product = product(product_id)
            changed_product["releaseAssetPolicy"] = "anything"
            with self.subTest(product=product_id), self.assertRaises(ValueError):
                self.validate(product_id, assets(product_id), changed_product)


class CatalogRecordTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory()
        self.previous_root = catalog.ROOT
        catalog.ROOT = Path(self.temporary.name)

    def tearDown(self) -> None:
        catalog.ROOT = self.previous_root
        self.temporary.cleanup()

    def write(self, relative: str, value: dict) -> Path:
        path = catalog.ROOT / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(value), encoding="utf-8")
        return path

    def add_product(self, product_id: str) -> dict:
        selected = product(product_id)
        repository = selected["sourceRepository"].removeprefix("https://github.com/")
        record = {
            "schemaVersion": 1,
            "productId": product_id,
            "version": VERSION,
            "channel": "stable",
            "centralTag": f"{product_id}-v{VERSION}",
            "releaseUrl": f"https://github.com/{catalog.REPOSITORY}/releases/tag/{product_id}-v{VERSION}",
            "cataloguedAt": "2026-11-22T18:00:00Z",
            "source": {
                "repository": repository,
                "tag": f"v{VERSION}",
                "tagObject": "b" * 40,
                "commit": "c" * 40,
                "publishedAt": "2026-11-22T17:00:00Z",
                "releaseUrl": f"https://github.com/{repository}/releases/tag/v{VERSION}",
            },
            "assets": assets(product_id),
        }
        self.write(f"catalog/{product_id}/releases/{VERSION}.json", record)
        self.write(
            f"channels/{product_id}/{catalog.channel_filename(product_id, 'stable')}",
            {
                "schemaVersion": 1,
                "productId": product_id,
                "channel": "stable",
                "updatedAt": "2026-11-22T18:00:00Z",
                "recordUrl": f"https://raw.githubusercontent.com/{catalog.REPOSITORY}/main/catalog/{product_id}/releases/{VERSION}.json",
                "release": {
                    "version": record["version"],
                    "centralTag": record["centralTag"],
                    "releaseUrl": record["releaseUrl"],
                    "source": {field: record["source"][field] for field in ("repository", "tag", "commit")},
                    "assets": record["assets"],
                },
            },
        )
        if product_id == "cc":
            legacy = json.loads((catalog.ROOT / "channels/cc/stable-v2.json").read_text(encoding="utf-8"))
            legacy["release"]["source"]["repository"] = catalog.CC_LEGACY_SOURCE_REPOSITORY
            self.write("channels/cc/stable.json", legacy)
        return record

    def test_two_products_use_their_own_tag_prefix_and_existing_record_schema(self) -> None:
        for product_id in ("hm", "cc"):
            self.add_product(product_id)
        self.write("products.json", {"schemaVersion": 1, "products": [product("hm"), product("cc")]})
        output = io.StringIO()
        with redirect_stdout(output):
            catalog.main()
        self.assertIn("Validated 2 products and 2 release channels.", output.getvalue())

    def test_legacy_checker_feed_only_allows_repository_redirect_alias(self) -> None:
        self.add_product("cc")
        self.write("products.json", {"schemaVersion": 1, "products": [product("cc")]})
        path = catalog.ROOT / "channels/cc/stable.json"
        original = json.loads(path.read_text(encoding="utf-8"))
        for field in ("repository", "commit", "tag", "hash", "version", "updatedAt", "recordUrl"):
            changed = copy.deepcopy(original)
            if field in ("repository", "commit", "tag"):
                changed["release"]["source"][field] = "wrong"
            elif field == "hash":
                changed["release"]["assets"][0]["sha256"] = "d" * 64
            elif field == "version":
                changed["release"]["version"] = "2026.11.21"
            elif field == "updatedAt":
                changed[field] = "2026-11-22T18:01:00Z"
            else:
                changed[field] = "https://example.com/record.json"
            self.write("channels/cc/stable.json", changed)
            with self.subTest(field=field), self.assertRaises(ValueError):
                catalog.main()
        self.write("channels/cc/stable.json", original)
        with redirect_stdout(io.StringIO()):
            catalog.main()
        canonical_path = catalog.ROOT / "channels/cc/stable-v2.json"
        canonical = json.loads(canonical_path.read_text(encoding="utf-8"))
        canonical["release"]["source"]["repository"] = catalog.CC_LEGACY_SOURCE_REPOSITORY
        self.write("channels/cc/stable-v2.json", canonical)
        with self.assertRaises(ValueError):
            catalog.validate_channel(canonical_path, product("cc"), "stable")

    def test_checker_record_rejects_hm_prefix_and_missing_source_provenance(self) -> None:
        record = self.add_product("cc")
        for change in ("tag", "commit", "tagObject", "publishedAt"):
            changed = copy.deepcopy(record)
            if change == "tag":
                changed["centralTag"] = f"hm-v{VERSION}"
            else:
                del changed["source"][change]
            path = self.write(f"catalog/cc/releases/{VERSION}.json", changed)
            with self.subTest(change=change), self.assertRaises(ValueError):
                catalog.validate_record(path, product("cc"), "stable")


if __name__ == "__main__":
    unittest.main()
