# JohnFLIX · Samsung Tizen and LG webOS

Lume for a TV remote, with a shared 1920 × 1080 layout, local typefaces and artwork from [Apple TV](../apple-tv/README.md). Each platform loads its own packaged app. The two packages use the same API, credentials and catalogue as the native clients. You supply the HTTPS origin of your JohnFLIX API on first launch.

The target is Samsung TV with Tizen 6 or newer and LG TV with webOS TV 6 or newer. Physical model support is pending device tests. The browser checks exercise the packaged code with synthetic video and do not certify codecs, firmware or store acceptance.

## Build and test

Use Node 24, npm, Python 3, FFmpeg with libvpx, `ar` and the [LG CLI](https://webostv.developer.lge.com/develop/tools/cli-dev-guide). From the repository root, run

```sh
npm install --global @webos-tools/cli@3.2.6
make smart-tv-package
```

The build reads [the shared version](../apple-tv/Version.xcconfig) and puts self-contained, classic-script payloads in `smart-tv/dist/Tizen` and `smart-tv/dist/webOS`. Open their `index.html` files directly for a keyboard test. Use `make smart-tv-build` to skip vendor packaging. For repeat tests, run `npm test && npm run build && npm run smoke` inside this directory. Set `TV_SHOTS` to an existing directory to save screenshots of the fictional catalogue.

| Output in `release/` | How to use it |
| --- | --- |
| `JohnFLIX-webOS-X.Y.Z.ipk` | Use LG Developer Mode, pair the TV in `ares-setup-device`, obtain the device key and install with `ares-install -d DEVICE FILE.ipk`. Launch with `ares-launch -d DEVICE org.johnflix.tv`. |
| `JohnFLIX-Tizen-X.Y.Z-unsigned.wgt` | Inspectable development archive. It cannot be installed on a Samsung TV. |
| `JohnFLIX-Tizen-X.Y.Z.wgt` | Produced when a Samsung signing profile is supplied. Validate the signature, distributor device list and target firmware before distribution. |

Package checks compare the files in the IPK and WGT with the tested build and generate SHA-256 files. The public workflow never imports a signing certificate. For Samsung, [create a Samsung TV certificate profile](https://developer.samsung.com/smarttv/develop/getting-started/setting-up-sdk/creating-certificates.html) outside the checkout. Keep the author key for updates and register the target device in the distributor certificate. With the Tizen CLI on your PATH, run

```sh
TIZEN_PROFILE='your-local-profile-name' make smart-tv-package
```

The configured profile must work or packaging fails. The script checks that the CLI emitted both signature files. Trust validation happens in Samsung tooling and on the target device. Never publish a development package as a store-ready release. See [the shared release checklist](../docs/tv-release.md).

## Using the remote

- Move with the arrows, press OK to select and use Back or Return to leave a screen. LG's pointer can select buttons directly. At the root, confirm before closing the app.
- Use the left index for all sections. **Explorar** opens the orbit map. Pick a neighbour to recenter or open **Ver ficha**. **Astra** filters by time, mood and viewing history.
- Artwork appears before a muted preview near two thirds of the video. Choose the speaker to enable sound. The preview controls and **Perfil** can pause previews. Reduced motion also suppresses autoplay.
- During playback, OK toggles pause, left and right seek ten seconds, and up toggles available captions. The next title appears with 20 seconds left. OK accepts, Down or Back cancels. The last ten seconds count down on the media clock. Matinê plays only its confirmed selection.
- Open **Perfil → Receber da Matinê**, enter the code on the web with the same account and confirm on the TV. **Sair da conta** clears the session. Studio, private mode and subtitle generation remain on the web.

## Server and device checks

Upgrade the API alongside the clients. Keep the `Origin`, `Authorization` and `X-Johnflix-TV` headers and allow OPTIONS to reach Django. Packaged file origins are handled in [the TV middleware](../backend/core/tv.py) for specific viewer endpoints with no cookies. No global CORS setting needs to change. Serve media and artwork over HTTPS. The media server should support range requests and permit cross-origin reads for VTT subtitles. Playback uses the TV's media engine, including native HLS when supported. Test your actual encodes, audio, seeking and TLS chain on each model.

By default tokens live in memory. **Manter a sessão nesta TV** opts into saving the API origin and refresh token in app-local storage. Use it only on a trusted device. The password is never saved by the app. Before sharing or retiring a TV, sign out and remove the app data.
