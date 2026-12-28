"""Build and install edlib (MIT) for a Windows Python that has no edlib wheel (PyPI ships none for Windows).

    python tools/build_edlib_windows.py .venv-oc\\Scripts\\python.exe [edlib-1.3.9.post1.tar.gz]

Why: the OpenCloning backend imports edlib at start-up; building it normally needs Microsoft C++ Build Tools (admin
install). This uses the self-contained Zig C++ compiler from PyPI instead (no admin, nothing installed system-wide):
  1. source = the PyPI sdist, verified against the sha256 pinned below (mismatch -> nothing is built);
  2. a throw-away build venv (next to the wheel output) gets pinned ziglang + Cython;
  3. edlib.pyx is re-cythonized (the shipped .cpp predates Python 3.13) and compiled with
     `zig c++ -target x86_64-windows-gnu`, linked against the interpreter's own pythonXY.lib (libc++ static);
  4. a normal wheel is written to toolchains/wheels/ and pip-installed into the target interpreter.
Correctness is checked by tests/test_third_party_libs.py (edlib vs a plain dynamic-programming edit distance).
"""
from __future__ import annotations

import base64
import csv
import hashlib
import io
import pathlib
import subprocess
import sys
import tarfile
import tempfile
import urllib.request
import zipfile

VERSION = "1.3.9.post1"
URL = ("https://files.pythonhosted.org/packages/0c/dd/caa71ef15b46375e01581812e52ec8e3f4da0686f370e8b9179eb5f748fb/"
       f"edlib-{VERSION}.tar.gz")
SHA256 = "b0fb6e85882cab02208ccd6daa46f80cb9ff1d05764e91bf22920a01d7a6fbfa"
BUILD_TOOLS = ["ziglang==0.15.2", "cython==3.2.9"]
ROOT = pathlib.Path(__file__).resolve().parents[1]
OUT = ROOT / "toolchains" / "wheels"


def run(*cmd, **kw):
    return subprocess.run([str(c) for c in cmd], check=True, **kw)


def main(argv):
    if len(argv) < 2:
        sys.exit(__doc__)
    target = pathlib.Path(argv[1]).resolve()
    info = subprocess.run([str(target), "-c", "import sys,sysconfig;print(sys.version_info[0],sys.version_info[1],"
                           "sys.base_prefix,sep='|')"], capture_output=True, text=True, check=True).stdout.strip()
    major, minor, base = info.split("|")
    tag = f"cp{major}{minor}"
    pylib = pathlib.Path(base) / "libs" / f"python{major}{minor}.lib"
    if not pylib.is_file():
        sys.exit(f"{pylib} not found: this interpreter cannot link extensions")
    data = pathlib.Path(argv[2]).read_bytes() if len(argv) > 2 else urllib.request.urlopen(URL, timeout=120).read()
    if hashlib.sha256(data).hexdigest() != SHA256:
        sys.exit("edlib source sha256 mismatch; nothing built")
    OUT.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=OUT) as tmp:
        tmp = pathlib.Path(tmp)
        with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as tf:
            tf.extractall(tmp, filter="data")
        src = tmp / f"edlib-{VERSION}"
        run(target, "-m", "venv", tmp / "bv")
        bpy = tmp / "bv" / "Scripts" / "python.exe"
        run(bpy, "-m", "pip", "install", "-q", *BUILD_TOOLS)
        run(bpy, "-m", "cython", "--cplus", "-3", src / "edlib.pyx", "-o", src / "edlib_wrap.cpp")
        pyd = src / f"edlib.{tag}-win_amd64.pyd"
        run(bpy, "-m", "ziglang", "c++", "-target", "x86_64-windows-gnu", "-O2", "-std=c++14", "-shared", "-DNDEBUG",
            "-I", src / "edlib" / "include", "-I", pathlib.Path(base) / "include",
            src / "edlib" / "src" / "edlib.cpp", src / "edlib_wrap.cpp", pylib, "-o", pyd)
        whl = OUT / f"edlib-{VERSION}-{tag}-{tag}-win_amd64.whl"
        di = f"edlib-{VERSION}.dist-info"
        files = {
            pyd.name: pyd.read_bytes(),
            f"{di}/METADATA": (f"Metadata-Version: 2.1\nName: edlib\nVersion: {VERSION}\nLicense: MIT\n"
                               "Summary: edlib built locally with zig c++ by LocalBench tools/build_edlib_windows.py\n").encode(),
            f"{di}/WHEEL": f"Wheel-Version: 1.0\nGenerator: localbench\nRoot-Is-Purelib: false\nTag: {tag}-{tag}-win_amd64\n".encode(),
            f"{di}/LICENSE": b"MIT License, Copyright (c) 2014 Martin Sosic (github.com/Martinsos/edlib)\n",
        }
        rows = []
        with zipfile.ZipFile(whl, "w", zipfile.ZIP_DEFLATED) as z:
            for name, content in files.items():
                z.writestr(name, content)
                h = base64.urlsafe_b64encode(hashlib.sha256(content).digest()).rstrip(b"=").decode()
                rows.append([name, f"sha256={h}", str(len(content))])
            rows.append([f"{di}/RECORD", "", ""])
            buf = io.StringIO()
            csv.writer(buf, lineterminator="\n").writerows(rows)
            z.writestr(f"{di}/RECORD", buf.getvalue())
    run(target, "-m", "pip", "install", "-q", "--force-reinstall", "--no-deps", whl)
    print(f"edlib {VERSION} ({tag}) -> {whl.name} installed into {target}")


if __name__ == "__main__":
    main(sys.argv)
