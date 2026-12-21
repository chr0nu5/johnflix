"""Tie a per-platform feature review to the code that was actually reviewed."""

import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess

ROOT = Path(__file__).resolve().parents[1]
REVIEW = ROOT / "docs/tv-review.json"
PATHS = ["backend", "frontend", "apple-tv", "android-tv"]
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
    parser.add_argument("--android")
    parser.add_argument("--tvos")
    args = parser.parse_args()
    version = dict(line.strip().split(" = ") for line in VERSION.read_text().splitlines() if line.strip())
    expected = {"version": version["MARKETING_VERSION"], "build": int(version["CURRENT_PROJECT_VERSION"]),
                "source": fingerprint()}
    if args.android or args.tvos:
        if not all(note and note.strip() for note in (args.android, args.tvos)):
            parser.error("Summarise the review for both TV apps.")
        REVIEW.write_text(json.dumps(dict(expected, android=args.android, tvos=args.tvos), indent=2) + "\n")
    review = json.loads(REVIEW.read_text())
    if (any(review.get(k) != v for k, v in expected.items()) or
            not all(review.get(k, "").strip() for k in ("android", "tvos"))):
        raise SystemExit("TV review is stale. Review feature changes on both clients. See docs/tv-release.md.")
    tag = os.environ.get("GITHUB_REF", "")
    if tag.startswith("refs/tags/v") and tag != "refs/tags/v" + expected["version"]:
        raise SystemExit("The release tag must match the shared TV version.")
    print("TV review OK", expected["version"], expected["build"])


if __name__ == "__main__":
    main()
