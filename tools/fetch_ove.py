"""Fetch the pinned Open Vector Editor build (full plasmid editor, MIT) for the optional DNA editing view.

    .venv\\Scripts\\python.exe tools/fetch_ove.py            # download from registry.npmjs.org
    .venv\\Scripts\\python.exe tools/fetch_ove.py FILE.tgz   # use an already downloaded tarball

Only umd/open-vector-editor.min.js, main.css, the woff/woff2/ttf fonts it references and the licence are extracted to
applications/web/static/vendor/ove/ (git-ignored build output, ~5 MB). The tarball is verified against the npm sha512
integrity pinned below; on a mismatch nothing is written.

IMPORTANT: the bundle contains a sequence-alignment tool that POSTs the sequences to http://j5server.teselagen.com when
used. Never call `window.createVectorEditor` directly: use labkit.js `drawSeqEditor`; the server's Content-Security-Policy
(connect-src 'self') is the enforcement that stops any such request.
"""
from __future__ import annotations

import base64
import hashlib
import io
import pathlib
import sys
import tarfile
import urllib.request

VERSION = "18.3.6"
URL = f"https://registry.npmjs.org/open-vector-editor/-/open-vector-editor-{VERSION}.tgz"
INTEGRITY = "sha512-nTVKhLQQVzuRMRRZS1Pbxo8I+M1IFwIWqnkCojt/ZAD5MxyPIZ5wn7rJluWVkZ+H6h7VPF9GAvi2q4XdyOHEig=="
# the fixed list of files served (applications/web/server.py builds its whitelist from the same names)
FILES = ("open-vector-editor.min.js", "main.css",
         "icons-16.13933033.ttf", "icons-16.1645f50f.woff", "icons-20.1ef633d3.woff", "icons-20.57b3e708.ttf",
         "ubuntu-mono-all-400-normal.c879328b.woff", "ubuntu-mono-cyrillic-400-normal.c367f416.woff2",
         "ubuntu-mono-cyrillic-ext-400-normal.eda1c494.woff2", "ubuntu-mono-greek-400-normal.22f3bfc9.woff2",
         "ubuntu-mono-greek-ext-400-normal.b3459900.woff2", "ubuntu-mono-latin-400-normal.18e32d9d.woff2",
         "ubuntu-mono-latin-ext-400-normal.b56e2315.woff2")
WANT = {f"package/umd/{f}": f for f in FILES}
WANT["package/LICENSE"] = "LICENSE.ove.txt"
DEST = pathlib.Path(__file__).resolve().parents[1] / "applications" / "web" / "static" / "vendor" / "ove"


def main(argv):
    data = pathlib.Path(argv[1]).read_bytes() if len(argv) > 1 else urllib.request.urlopen(URL, timeout=300).read()
    got = "sha512-" + base64.b64encode(hashlib.sha512(data).digest()).decode()
    if got != INTEGRITY:
        sys.exit(f"integrity mismatch: {got}")
    DEST.mkdir(parents=True, exist_ok=True)
    with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as tf:
        for member, name in WANT.items():
            (DEST / name).write_bytes(tf.extractfile(member).read())
    (DEST / "VERSION.txt").write_text(f"open-vector-editor {VERSION}\n{URL}\n{INTEGRITY}\n"
                                      f"tarball sha256 {hashlib.sha256(data).hexdigest()}\n", encoding="utf-8")
    print(f"Open Vector Editor {VERSION} -> {DEST}")


if __name__ == "__main__":
    main(sys.argv)
