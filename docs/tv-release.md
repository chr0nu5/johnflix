# Releasing JohnFLIX across web, Android TV and Apple TV

1. Compare changes since the last release in the web app, API and both TV projects. Check authentication, home, collections, discovery, lists, playback, progress, following episodes and Matinê. Implement relevant viewer features for **each** remote control. Document platform-specific differences, including any features that stay on the web.
2. Increase both values in [Version.xcconfig](../apple-tv/Version.xcconfig). Android and Xcode read the same version and build number. Keep the application identifiers and signing keys stable for in-place updates.
3. Stage the reviewed files. Run the [server and web checks](../CONTRIBUTING.md), [Android tests](../android-tv/README.md) and [tvOS contracts](../apple-tv/README.md). Test with disposable accounts, including pause, seek, resume, cancellation, crossing seasons and finishing a scheduled programme.
4. Record what changed and what you tested with `python3 scripts/tv_review.py --android "Android findings" --tvos "Apple TV findings"`. Add [the review](tv-review.json) to the commit. The script fingerprints tracked source files in all four projects. Changing them invalidates the review. This detects stale reviews and depends on the maintainer to verify feature behaviour.
5. On a trusted Mac, run `make tv-release` with the signing environment below. Check versions, the APK signature and the SHA-256 file. The Apple build targets the simulator. Distribution to a physical Apple TV requires a separately provisioned Xcode archive.
6. Review staged changes and run `python3.13 scripts/release.py` on the committed revision. Push only the intended public branch. Check [API and web](https://github.com/chr0nu5/johnflix/actions/workflows/release.yml) and [both TVs](https://github.com/chr0nu5/johnflix/actions/workflows/tv.yml) for that SHA. Use a matching `vX.Y.Z` tag and the signed APK with its checksum for a release. Never attach credentials or test data.
7. Deploy from the separately secured environment only after reviewing the [upgrade steps](operations.md). Promote the reviewed source in one direction. Keep the private repository’s history, secrets and server configuration private. Verify the live version and importer after an authorised deployment.

## Signing

Provide `JF_TV_STORE` as the absolute path to a private PKCS12 keystore with alias `johnflix` and `JF_TV_PASSWORD` from a secret store. Use the same password for the store and alias. Back up the key and password securely outside the checkout. Keep signing credentials away from pull request builds. CI uses an ephemeral debug key for its downloadable test APK.

`make tv-release` builds and verifies local artifacts. It does not publish to stores, change GitHub visibility or contact a deployment server. Set `GRADLE` to the Gradle executable if it is outside your PATH.
