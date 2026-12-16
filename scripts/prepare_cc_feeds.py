"""Prepare all CC update feeds from one catalogue record, without publishing.

The native and legacy clients have different metadata contracts, but must
advertise the same installer and portable bytes. Generate them together after
recording real publication metadata; validate the complete local catalogue
before the files are ready for a single promotion commit.
"""

from __future__ import annotations

import argparse
import json
import os
import tempfile
from pathlib import Path

import validate_catalog as catalogue


def replace_file(path: Path, data: bytes) -> None:
    """Replace one local file without exposing a partially written document."""
    temporary: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(dir=path.parent, prefix=".cc-feed-", delete=False) as handle:
            temporary = Path(handle.name)
            handle.write(data)
        os.replace(temporary, path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def prepare(version: str, *, allow_pending: bool = False, check: bool = False) -> None:
    """Generate or check the three feeds for an explicitly selected CC version.

    Pending records require an explicit local-review flag. Normal operation
    requires observed publication metadata, matching provenance and package
    verification. A failed write or final validation restores the previous
    local feed bytes. This does not upload assets, activate feeds or change HM.
    """
    products = catalogue.read_json(catalogue.ROOT / "products.json")["products"]
    product = next(p for p in products if p["id"] == "cc")
    catalogue.validate_version(version, product, "CC feed version")
    record = catalogue.validate_record(
        catalogue.ROOT / f"catalog/cc/releases/{version}.json", product, "stable", allow_pending
    )
    feeds = catalogue.cc_feeds_for_record(record)
    paths = {name: catalogue.ROOT / f"channels/cc/{name}.json" for name in feeds}
    if check:
        for name, path in paths.items():
            catalogue.require(catalogue.json_equal(catalogue.read_json(path), feeds[name]),
                              f"{path.relative_to(catalogue.ROOT)}: regenerate CC feeds")
        catalogue.main(allow_pending)
        return

    originals = {path: path.read_bytes() if path.exists() else None for path in paths.values()}
    try:
        for name, path in paths.items():
            replace_file(path, (json.dumps(feeds[name], indent=2) + "\n").encode("utf-8"))
        catalogue.main(allow_pending)
    except Exception:
        # These are working-copy files. Rollback keeps an interrupted local
        # preparation from looking ready for the later publication commit.
        for path, previous in originals.items():
            if previous is None:
                path.unlink(missing_ok=True)
            else:
                replace_file(path, previous)
        raise


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("version", help="Exact CC catalogue version to advertise")
    parser.add_argument("--allow-pending", action="store_true",
                        help="Prepare unpublished candidate feeds for local review only")
    parser.add_argument("--check", action="store_true", help="Verify all feeds without writing")
    options = parser.parse_args()
    prepare(options.version, allow_pending=options.allow_pending, check=options.check)
