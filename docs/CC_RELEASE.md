# Channel Checker release policy

Channel Checker releases contain a Windows installer and a portable ZIP, with an optional PNG preview. The catalogue records the annotated source tag, exact build commit, asset sizes, SHA-256 hashes, GitHub publication metadata and Windows verification results.

Setup installs the Microsoft Visual C++ Redistributable (x64) when the installed runtime is missing or older than 14.50.35719. The portable ZIP requires a compatible system runtime. Both packages contain Qt 6.10.2 distribution notices and corresponding QtBase source.

Native Channel Checker checks `channels/cc/native-stable-v1.json` over HTTPS. This feed identifies `cc-native-stable-v1`, Windows x64, and the native installer AppId. It contains only the exact Setup and portable assets and annotated source provenance from the catalogue. Never redirect legacy WPF or Hotkey Manager feeds to this installer. Legacy imports remain explicit and read-only.

Setup installations download strictly newer versions while idle, verify their size and SHA-256, and ask before installation. Portable copies offer only the portable ZIP. Metadata and downloads drain before scans and on close. The installer retains the existing native installation and data paths.

A record with `status: pending-publication` may be checked locally with `python scripts/validate_catalog.py --allow-pending`. Its new asset IDs and upload timestamps must remain null until observed on GitHub. The normal validator rejects pending records. Publication requires the real download URLs to serve the recorded bytes, observed upload metadata in the catalogue, and a successful normal validation. Activate the native feed only after those conditions hold. Existing release URLs remain stable when assets are replaced.

Verification results apply only to the source commit and asset hashes recorded with them. Results retained from an earlier build do not verify later packages. Record any test-environment workaround and its scope alongside the results; a qualified Sandbox result must not be described as an unmodified guest pass. The installer does not modify security policy.
