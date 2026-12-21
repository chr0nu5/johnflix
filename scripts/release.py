"""Build a source-only archive from the current commit and scan it before delivery."""

import hashlib
from pathlib import Path
import subprocess
import tarfile
from tempfile import TemporaryDirectory

SCANNER = "zricethezav/gitleaks@sha256:e1b35e12a8c6fa8901f060459cfb6b2fc4c484d3afbe3b029733a3bbfab07055"
ROOT = Path(__file__).resolve().parents[1]


def main():
    rev = subprocess.check_output(["git", "rev-parse", "--short=12", "HEAD"], cwd=ROOT, text=True).strip()
    out = ROOT / "release"
    out.mkdir(exist_ok=True)
    with TemporaryDirectory(prefix="jf-public-") as tmp:
        folder = Path(tmp)
        artifact = folder / f"johnflix-{rev}.tar.gz"
        subprocess.run(
            ["git", "archive", "--format=tar.gz", "--prefix=johnflix/", "-o", str(artifact), "HEAD"],
            cwd=ROOT,
            check=True,
        )
        with tarfile.open(artifact) as archive:
            for entry in archive:
                path = Path(entry.name)
                local = path.name.startswith(".env") and path.name != ".env.example"
                if local or any(
                    part in {".git", "resources", "node_modules", "proposta-johnflix"} for part in path.parts
                ):
                    raise SystemExit(f"Refusing to publish {path}")
                if not (entry.isfile() or entry.isdir()):
                    raise SystemExit(f"Unexpected archive entry {path}")
            archive.extractall(folder, filter="data")
        subprocess.run(
            [
                "docker",
                "run",
                "--rm",
                "--network=none",
                "--read-only",
                "--cap-drop=ALL",
                "--security-opt=no-new-privileges",
                "-v",
                f"{folder / 'johnflix'}:/src:ro",
                SCANNER,
                "dir",
                "--no-banner",
                "--redact=100",
                "--exit-code=1",
                "/src",
            ],
            check=True,
        )
        digest = hashlib.sha256(artifact.read_bytes()).hexdigest()
        output = out / artifact.name
        output.write_bytes(artifact.read_bytes())
        (out / (output.name + ".sha256")).write_text(f"{digest}  {output.name}\n")
        print(output)


if __name__ == "__main__":
    main()
