#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")"
out=$(mktemp -d "${TMPDIR:-/tmp}/johnflix-tv.XXXXXX")
xcrun swiftc JohnFLIX/Catalog.swift JohnFLIX/CatalogLabels.swift JohnFLIX/Captions.swift Tests/Contracts.swift -o "$out/Contracts"
"$out/Contracts"
plutil -lint Info.plist JohnFLIX.xcodeproj/project.pbxproj
