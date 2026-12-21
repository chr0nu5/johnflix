# JohnFLIX for Android TV

Native Android TV and Google TV client for Android 8.0 or later. The Portuguese interface uses the Lume artwork and fonts shared with [Apple TV](../apple-tv/README.md). Media3 plays progressive MP4 and HLS. Device codec support varies.

## Install

Use an Android TV or Google TV device that allows app installation. For a locally signed build, run `adb -s DEVICE_SERIAL install -r release/JohnFLIX-Android-TV-1.0.0.apk`, replacing the serial and version with yours. Enter the HTTPS origin of the Django API, then your JohnFLIX username and password. The app uses Android Keystore to protect its session. Sign out before switching servers.

Use the directional pad to move between rows and titles. Select opens details. Press Back during the next-episode prompt to cancel it. Outside a Matinê programme the server decides which episode follows. Inside one, playback stops after the last scheduled title.

From **Matinê**, enter the displayed code on your web ticket using the same account. Confirm the programme on the TV. The code expires after ten minutes.

## Build and test

Use JDK 21 or a compatible JDK, Gradle 9.8.2 and Android SDK Platform 37.0 with build tools 37.0.0. Set `ANDROID_HOME`. Run from the repository root.

```sh
gradle -p android-tv testDebugUnitTest lintDebug assembleDebug
adb -s DEVICE_SERIAL install -r android-tv/build/outputs/apk/debug/JohnFLIX-debug.apk
```

For the disposable demo, run `make demo PYTHON=python3.13` on the host and `adb -s DEVICE_SERIAL reverse tcp:8128 tcp:8128`. In the debug app, use `http://127.0.0.1:8128` and the generated credentials. The debug app has a separate application ID. Plain HTTP is limited to the two emulator loopback addresses in debug builds. Release builds require HTTPS.

See [TV release instructions](../docs/tv-release.md) for signing and updates. CI produces a disposable test APK. A release installed with a different key cannot replace a previous installation in place.

## Scope

The TV client covers the mixed home, films, series, seasons, search, related titles, Astra time filters, watchlist, favourites, playlists, Matinê handoff, progress and automatic next episodes. Explore uses rows of related titles on Android. The web app owns Studio, private mode, generative chat and subtitle management. Android has basic WebVTT support. Inline previews and the full tvOS discovery layout remain separate work.

Samsung Tizen needs a separate package and certification. See [Samsung TV packaging](https://developer.samsung.com/tv-seller-office/guides/applications/registering-application.html).
