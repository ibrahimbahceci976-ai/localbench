"""Fetch the pinned Mol* viewer build for the optional structure viewer (P2).

    .venv\\Scripts\\python.exe tools/fetch_molstar.py            # download from registry.npmjs.org
    .venv\\Scripts\\python.exe tools/fetch_molstar.py FILE.tgz   # use an already downloaded tarball

Only build/viewer/molstar.js, molstar.css and the LICENSE are extracted to applications/web/static/vendor/molstar/
(git-ignored: build output, ~5 MB). The tarball is verified against the npm sha512 integrity pinned below; on a
mismatch nothing is written. The page loads Mol* only when the user opens a structure.
"""
from __future__ import annotations

import base64
import hashlib
import io
import pathlib
import sys
import tarfile
import urllib.request

VERSION = "5.13.1"
URL = f"https://registry.npmjs.org/molstar/-/molstar-{VERSION}.tgz"
INTEGRITY = "sha512-iExD98bJN2P4JK6+pVMwdJlPePldBH8oNT0pZhs8ucxOp086NU2b/gThKwYMC3SWkdmv++a1g4fGwKfu4Glx1w=="
WANT = {"package/build/viewer/molstar.js": "molstar.js", "package/build/viewer/molstar.css": "molstar.css",
        "package/LICENSE": "LICENSE.molstar.txt"}
DEST = pathlib.Path(__file__).resolve().parents[1] / "applications" / "web" / "static" / "vendor" / "molstar"


def main(argv):
    data = pathlib.Path(argv[1]).read_bytes() if len(argv) > 1 else urllib.request.urlopen(URL, timeout=120).read()
    got = "sha512-" + base64.b64encode(hashlib.sha512(data).digest()).decode()
    if got != INTEGRITY:
        sys.exit(f"integrity mismatch: {got}")
    DEST.mkdir(parents=True, exist_ok=True)
    with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as tf:
        for member, name in WANT.items():
            (DEST / name).write_bytes(tf.extractfile(member).read())
    (DEST / "VERSION.txt").write_text(f"molstar {VERSION}\n{URL}\n{INTEGRITY}\n"
                                      f"tarball sha256 {hashlib.sha256(data).hexdigest()}\n", encoding="utf-8")
    print(f"Mol* {VERSION} -> {DEST}")


if __name__ == "__main__":
    main(sys.argv)
