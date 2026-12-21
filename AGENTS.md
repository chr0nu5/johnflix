# JohnFLIX releases

When the maintainer asks “faça um release” or requests a release in any language, follow [the release checklist](docs/tv-release.md). Include Android TV, Apple TV, Samsung Tizen and LG webOS in the same review as the web app and API. Implement relevant viewer features on all four platforms and record any intentional differences. A passing build alone cannot establish feature parity.

Keep public source and private deployment history separate. Never merge a private deployment branch into a public branch or push all refs. Never include a database, real account, signing key, personal contact, private URL or production screenshot. Keep deployment credentials outside the public repository. Use normal commits unless explicitly instructed otherwise.
