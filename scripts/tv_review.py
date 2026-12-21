"""Tie a per-platform feature review to the code that was actually reviewed."""

import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess

ROOT = Path(__file__).resolve().parents[1]
REVIEW = ROOT / "docs/tv-review.json"
PATHS = ["backend", "frontend", "apple-tv", "android-tv", "smart-tv"]
PLATFORMS = ("android", "tvos", "tizen", "webos")
VERSION = ROOT / "apple-tv/Version.xcconfig"


def fingerprint():
    paths = subprocess.check_output(["git", "ls-files", "-z", "--", *PATHS], cwd=ROOT)
    digest = hashlib.sha256()
    for name in sorted(filter(None, paths.split(b"\0"))):
        if name.endswith(b".md"):
            continue
        content = (ROOT / os.fsdecode(name)).read_bytes()
        digest.update(name + b"\0" + hashlib.sha256(content).digest())
    return digest.hexdigest()


def main():
    parser = argparse.ArgumentParser()
    for platform in PLATFORMS:
        parser.add_argument("--" + platform)
    args = parser.parse_args()
    version = dict(line.strip().split(" = ") for line in VERSION.read_text().splitlines() if line.strip())
    expected = {"version": version["MARKETING_VERSION"], "build": int(version["CURRENT_PROJECT_VERSION"]),
                "source": fingerprint()}
    notes = vars(args)
    if any(note is not None for note in notes.values()):
        if not all(note and note.strip() for note in notes.values()):
            parser.error("Summarise the review for all four TV platforms.")
        REVIEW.write_text(json.dumps(dict(expected, **notes), indent=2) + "\n")
    review = json.loads(REVIEW.read_text())
    if (any(review.get(k) != v for k, v in expected.items()) or
            not all(review.get(k, "").strip() for k in PLATFORMS)):
        raise SystemExit("TV review is stale. Review feature changes on all TV clients. See docs/tv-release.md.")
    tag = os.environ.get("GITHUB_REF", "")
    if tag.startswith("refs/tags/v") and tag != "refs/tags/v" + expected["version"]:
        raise SystemExit("The release tag must match the shared TV version.")
    print("TV review OK", expected["version"], expected["build"])


if __name__ == "__main__":
    main()
