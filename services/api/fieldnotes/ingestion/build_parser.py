"""Build only the isolated parser and its hash-locked dependency; never copy the repo/.env."""

import shutil
import subprocess
import tempfile
import tomllib
from pathlib import Path


def main() -> None:
    root = Path(__file__).resolve().parents[4]
    lock = tomllib.loads((root / "services/api/uv.lock").read_text())
    package = next(p for p in lock["package"] if p["name"] == "pypdf")
    if package["version"] != "6.20.1":
        raise SystemExit("Update the parser pipeline/image version before changing pypdf.")
    with tempfile.TemporaryDirectory(prefix="fieldnotes-parser-build-") as scratch:
        context = Path(scratch)
        shutil.copy(root / "infra/pdf-parser/Dockerfile", context)
        for name in ("pdf_contract.py", "pdf_child.py"):
            shutil.copy(root / "services/api/fieldnotes/ingestion" / name, context)
        hashes = " ".join("--hash=" + wheel["hash"] for wheel in package["wheels"])
        (context / "requirements.txt").write_text(f"pypdf=={package['version']} {hashes}\n")
        subprocess.run(
            ["docker", "build", "--tag", "fieldnotes-pdf:6.20.1-v1", scratch], check=True
        )


if __name__ == "__main__":
    main()
