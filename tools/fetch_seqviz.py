"""Fetch the pinned SeqViz build (circular/linear plasmid map viewer, MIT) for the optional DNA map view.

    .venv\\Scripts\\python.exe tools/fetch_seqviz.py            # download from registry.npmjs.org
    .venv\\Scripts\\python.exe tools/fetch_seqviz.py FILE.tgz   # use an already downloaded tarball

Only dist/seqviz.min.js (self-contained: React is bundled) and the licence files are extracted to
applications/web/static/vendor/seqviz/ (git-ignored build output, ~0.6 MB). The tarball is verified against the
npm sha512 integrity pinned below; on a mismatch nothing is written.

IMPORTANT: the bundle loads Google Fonts on render() and can fetch NCBI/iGEM records when an `accession` is given. Never call
`window.seqviz.Viewer` directly: use labkit.js `drawSeqMap`, which forces `disableExternalFonts` and drops `accession`
(the server's Content-Security-Policy is the second line of defence).
"""
from __future__ import annotations

import base64
import hashlib
import io
import pathlib
import sys
import tarfile
import urllib.request

VERSION = "3.10.26"
URL = f"https://registry.npmjs.org/seqviz/-/seqviz-{VERSION}.tgz"
INTEGRITY = "sha512-XkfVYVd1kHy8NzdgbcoWws+LZE/HkuSgmx0s5G8kZD4VtBNIQlSYk++wD0tlKhiRIZzx/LwKTfpE7+4ZZo4tRg=="
WANT = {"package/dist/seqviz.min.js": "seqviz.min.js", "package/dist/seqviz.min.js.LICENSE.txt": "seqviz.min.js.LICENSE.txt",
        "package/LICENSE": "LICENSE.seqviz.txt"}
DEST = pathlib.Path(__file__).resolve().parents[1] / "applications" / "web" / "static" / "vendor" / "seqviz"


def main(argv):
    data = pathlib.Path(argv[1]).read_bytes() if len(argv) > 1 else urllib.request.urlopen(URL, timeout=120).read()
    got = "sha512-" + base64.b64encode(hashlib.sha512(data).digest()).decode()
    if got != INTEGRITY:
        sys.exit(f"integrity mismatch: {got}")
    DEST.mkdir(parents=True, exist_ok=True)
    with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as tf:
        for member, name in WANT.items():
            (DEST / name).write_bytes(tf.extractfile(member).read())
    (DEST / "VERSION.txt").write_text(f"seqviz {VERSION}\n{URL}\n{INTEGRITY}\n"
                                      f"tarball sha256 {hashlib.sha256(data).hexdigest()}\n", encoding="utf-8")
    print(f"SeqViz {VERSION} -> {DEST}")


if __name__ == "__main__":
    main(sys.argv)
