"""Fetch only the ACD definition files REA-Lab needs from the locked EMBOSS 6.6.0 source tarball.

The tool catalogue (engine/rea/registry/catalog.py) parses
sources/emboss/EMBOSS-6.6.0/emboss/acd/<tool>.acd, but sources/emboss/ is not committed (size).
This script makes a fresh clone / CI runner testable without building EMBOSS:

  1. use a local tarball (--tarball, or sources/emboss/EMBOSS-6.6.0.tar.gz if present) or download it,
  2. verify its SHA-256 against sources/LOCK.json (mandatory, no override),
  3. extract only the five ACD files (pepstats, iep, pepinfo, needle, water).

No binaries are built or extracted. Standard library only.

Usage:  python tools/fetch_emboss_acd.py [--tarball PATH]
"""
from __future__ import annotations

import argparse
import hashlib
import json
import pathlib
import shutil
import sys
import tarfile
import tempfile
import urllib.request

ROOT = pathlib.Path(__file__).resolve().parents[1]
LOCK = ROOT / "sources" / "LOCK.json"
LOCAL_TARBALL = ROOT / "sources" / "emboss" / "EMBOSS-6.6.0.tar.gz"
ACD_DIR = ROOT / "sources" / "emboss" / "EMBOSS-6.6.0" / "emboss" / "acd"
TOOLS = ["pepstats", "iep", "pepinfo", "needle", "water"]
MEMBER = "EMBOSS-6.6.0/emboss/acd/{}.acd"
# The locked URL first, then well-known mirrors of the same official release file.
MIRRORS = [
    "https://ftp.ebi.ac.uk/pub/software/unix/EMBOSS/EMBOSS-6.6.0.tar.gz",
    "ftp://ftp.ebi.ac.uk/pub/software/unix/EMBOSS/EMBOSS-6.6.0.tar.gz",
]


def sha256(path: pathlib.Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def download(urls: list[str], dest: pathlib.Path, expected: str) -> None:
    errors = []
    for url in urls:
        try:
            print(f"downloading {url}")
            with urllib.request.urlopen(url, timeout=120) as r, open(dest, "wb") as out:
                shutil.copyfileobj(r, out)
        except Exception as e:  # network errors differ per scheme (URLError, ftplib errors, timeouts)
            errors.append(f"{url}: {e}")
            continue
        got = sha256(dest)
        if got == expected:
            return
        errors.append(f"{url}: sha256 mismatch ({got})")
    raise SystemExit("could not obtain a verified EMBOSS tarball:\n  " + "\n  ".join(errors))


def extract_acd(tarball: pathlib.Path) -> None:
    ACD_DIR.mkdir(parents=True, exist_ok=True)
    with tarfile.open(tarball, "r:gz") as tf:
        for tool in TOOLS:
            src = tf.extractfile(MEMBER.format(tool))   # exact member names only: no path traversal possible
            if src is None:
                raise SystemExit(f"{MEMBER.format(tool)} missing from tarball")
            (ACD_DIR / f"{tool}.acd").write_bytes(src.read())
            print(f"  {ACD_DIR.relative_to(ROOT) / (tool + '.acd')}")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--tarball", type=pathlib.Path, help="use this local EMBOSS-6.6.0.tar.gz instead of downloading")
    args = ap.parse_args(argv)

    if all((ACD_DIR / f"{t}.acd").exists() for t in TOOLS) and not args.tarball:
        print("ACD files already present; nothing to do")
        return 0

    lock = json.loads(LOCK.read_text(encoding="utf-8"))["emboss"]
    expected = lock["sha256"]
    tarball = args.tarball or (LOCAL_TARBALL if LOCAL_TARBALL.exists() else None)
    with tempfile.TemporaryDirectory() as tmp:
        if tarball is None:
            tarball = pathlib.Path(tmp) / "EMBOSS-6.6.0.tar.gz"
            download([lock["url"], *MIRRORS], tarball, expected)
        elif sha256(tarball) != expected:
            raise SystemExit(f"{tarball}: sha256 does not match sources/LOCK.json")
        print(f"verified sha256 {expected[:16]}…; extracting ACD files:")
        extract_acd(tarball)
    return 0


if __name__ == "__main__":
    sys.exit(main())
