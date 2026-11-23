# Channel Checker updater compatibility

Channel Checker's source repository is `LOOKaUSERNAME/mabi-tools-cc`.
The canonical stable feed is `channels/cc/stable-v2.json`; it and the release
catalogue use that current repository name.

The first public updater reads `channels/cc/stable.json` and requires the old
repository spelling. Keep that file as a compatibility feed for installed
copies. It must exactly mirror the canonical feed, except that
`release.source.repository` retains `LOOKaUSERNAME/mabi-tools-channel-checker`,
GitHub's redirect alias for the renamed repository. This is an updater
compatibility detail, not the current repository name.

Update both feeds together from the same verified release record. The validator
checks their versions, source commits, asset hashes, timestamps, and all other
fields agree, allowing only that exact repository-alias difference.
