"""Install pLannotate (automatic plasmid annotation) for Windows under toolchains/plannotate/ (git-ignored, ~1.3 GB).

    python tools/setup_plannotate.py

What is pinned and what is not (corrected after the audit of 22 December 2026):
  * every file downloaded here is pinned by sha256 and verified before use (NCBI's md5 for BLAST+ as well);
  * pLannotate itself comes from one fixed git commit, and its source tarball now has its sha256 too;
  * NOT pinned: the transitive Python dependencies pip resolves for that install (pandas, bokeh, streamlit ...).
    requirements-plannotate.lock.txt records the versions that are installed and tested here, but a real
    --require-hashes lock is still open work; until it exists this environment is reproducible by version, not
    byte for byte.
  * Infernal is fetched over plain http://eddylab.org; the sha256 check is what makes that safe, not the transport.
Nothing is installed system-wide.
  * pLannotate 1.2.5, git commit fa77888f (GPL-3.0)      -> own venv toolchains/plannotate/venv (Python 3.11)
  * pLannotate databases v1.2.0 (BLAST_dbs.tar.gz)       -> inside that venv's plannotate/data/BLAST_dbs
  * NCBI BLAST+ 2.17.0 win64 (public domain)            -> toolchains/plannotate/bin (blastn, makeblastdb + DLLs)
  * DIAMOND 2.2.9 Windows (GPL-3.0)                      -> toolchains/plannotate/bin
  * ripgrep 16.0.0 x86_64-pc-windows-msvc (MIT/Unlicense) -> toolchains/plannotate/bin
  * Infernal 1.1.5 source (BSD-3-Clause)                 -> built with the project MSYS2 into toolchains/plannotate/infernal
  * pLannotate's own expected-annotation snapshot + example FASTA -> toolchains/plannotate/testdata (for the tests)
Run it with tools/plannotate_win.py. Steps that are already done are skipped.
"""
from __future__ import annotations

import hashlib
import os
import pathlib
import shutil
import subprocess
import sys
import tarfile
import urllib.request
import zipfile

ROOT = pathlib.Path(__file__).resolve().parents[1]
T = ROOT / "toolchains" / "plannotate"
DL = T / "downloads"
PY311 = pathlib.Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "Python" / "Python311" / "python.exe"
COMMIT = "fa77888f929db3a240ebf49c4266318953601029"
FILES = {
    "BLAST_dbs.tar.gz": ("https://github.com/mmcguffi/pLannotate/releases/download/v1.2.0/BLAST_dbs.tar.gz",
                         "34c7bacb1c73bd75129e16990653f73b3eba7e3cdb3816a55d3989a7601f2137"),
    "ncbi-blast-2.17.0+-x64-win64.tar.gz": (
        "https://ftp.ncbi.nlm.nih.gov/blast/executables/blast+/2.17.0/ncbi-blast-2.17.0+-x64-win64.tar.gz",
        "ccde8788641e8f4137536aaadedfeac2f3599dbbc6166e701b5d89d19fa79038"),
    "diamond-windows.zip": ("https://github.com/bbuchfink/diamond/releases/download/v2.2.9/diamond-windows.zip",
                            "72c38e1bf0e0822389f72192ec284479ea8df92ad89435b38a38a04e412006b3"),
    "ripgrep.zip": ("https://github.com/BurntSushi/ripgrep/releases/download/16.0.0/ripgrep-16.0.0-x86_64-pc-windows-msvc.zip",
                    "f418ae83e63046a94a7b5f3a44bf3a169f66e689164856ecee02547131c73931"),
    "infernal-1.1.5.tar.gz": ("http://eddylab.org/infernal/infernal-1.1.5.tar.gz",
                              "ad4ddae02f924ca7c85bc8c4a79c9f875af8df96aeb726702fa985cbe752497f"),
    # Test data only, but pinned all the same (audit, small item 8). GitHub builds this archive on request; the
    # bytes have been identical on every fetch so far (verified again 23.12.2026). If GitHub ever re-compresses it
    # the check will fail loudly rather than quietly accept a different tree - compare against COMMIT and re-pin.
    "pLannotate-src.tar.gz": (f"https://codeload.github.com/barricklab/pLannotate/tar.gz/{COMMIT}",
                              "fae84e5908d5beff864630e864ed945284f0b01758764c0363c5989cef1f4629"),
}
BLAST_MD5 = "dcd973097407a2910061ff4fb51b09fb"


def fetch(name):
    url, sha = FILES[name]
    f = DL / name
    if not f.is_file():
        DL.mkdir(parents=True, exist_ok=True)
        print("downloading", url)
        with urllib.request.urlopen(url, timeout=600) as r, open(f.with_suffix(".part"), "wb") as out:
            shutil.copyfileobj(r, out)
        f.with_suffix(".part").rename(f)
    if sha and hashlib.sha256(f.read_bytes()).hexdigest() != sha:
        f.unlink()
        sys.exit(f"{name}: sha256 mismatch (file removed)")
    return f


def main():
    bin_ = T / "bin"
    bin_.mkdir(parents=True, exist_ok=True)
    blast = fetch("ncbi-blast-2.17.0+-x64-win64.tar.gz")
    if hashlib.md5(blast.read_bytes()).hexdigest() != BLAST_MD5:
        sys.exit("BLAST+ md5 mismatch")
    if not (bin_ / "blastn.exe").is_file():
        with tarfile.open(blast) as tf:
            for m in tf.getmembers():
                n = pathlib.PurePosixPath(m.name)
                if n.parent.name == "bin" and (n.name in ("blastn.exe", "makeblastdb.exe") or n.suffix == ".dll"):
                    (bin_ / n.name).write_bytes(tf.extractfile(m).read())
                if n.name == "LICENSE" and len(n.parts) == 2:
                    (bin_ / "LICENSE.blast.txt").write_bytes(tf.extractfile(m).read())
    with zipfile.ZipFile(fetch("diamond-windows.zip")) as z:
        (bin_ / "diamond.exe").write_bytes(z.read("diamond.exe"))
    with zipfile.ZipFile(fetch("ripgrep.zip")) as z:
        rg = next(n for n in z.namelist() if n.endswith("/rg.exe"))
        (bin_ / "rg.exe").write_bytes(z.read(rg))
    venv_py = T / "venv" / "Scripts" / "python.exe"
    if not venv_py.is_file():
        subprocess.run([str(PY311), "-m", "venv", str(T / "venv")], check=True)
        subprocess.run([str(venv_py), "-m", "pip", "install", "-q",
                        f"plannotate @ git+https://github.com/barricklab/pLannotate@{COMMIT}"], check=True)
    data = pathlib.Path(subprocess.run([str(venv_py), "-c", "import plannotate,os;print(os.path.dirname(plannotate.__file__))"],
                                       capture_output=True, text=True, check=True).stdout.strip()) / "data"
    if not (data / "BLAST_dbs" / "swissprot.dmnd").is_file():
        with tarfile.open(fetch("BLAST_dbs.tar.gz")) as tf:
            tf.extractall(data, filter="data")
    if not (T / "infernal" / "bin" / "cmscan.exe").is_file():
        src = T / "build"
        with tarfile.open(fetch("infernal-1.1.5.tar.gz")) as tf:
            tf.extractall(src, filter="data")
        msys = ROOT / "toolchains" / "msys64" / "usr" / "bin" / "bash.exe"
        posix = lambda p: "/" + p.as_posix().replace(":", "", 1)
        env = dict(os.environ, HOME="/home/rea", MSYSTEM="MSYS", CHERE_INVOKING="1", MSYS2_PATH_TYPE="minimal")
        subprocess.run([str(msys), "-lc", f"cd {posix(src / 'infernal-1.1.5')} && ./configure --prefix={posix(T / 'infernal')}"
                        " && make -j8 && make install"], env=env, check=True)
    td = T / "testdata"
    if not (td / "example_fasta_annotations.json").is_file():
        td.mkdir(exist_ok=True)
        with tarfile.open(fetch("pLannotate-src.tar.gz")) as tf:
            for m in tf.getmembers():
                if m.isfile() and m.name.endswith(("tests/test_data/example_fasta_annotations.json",
                                                   "tests/test_data/pXampl3.fa", "tests/test_data/pXampl3.csv")):
                    (td / pathlib.PurePosixPath(m.name).name).write_bytes(tf.extractfile(m).read())
    print("pLannotate ready:", venv_py)


if __name__ == "__main__":
    main()
