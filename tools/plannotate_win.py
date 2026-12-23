"""Run pLannotate (automatic plasmid annotation, GPL-3.0) on Windows, fully offline.

    toolchains\\plannotate\\venv\\Scripts\\python.exe tools\\plannotate_win.py INPUT.(fasta|gb) OUTDIR [--linear]

Writes OUTDIR/<name>_pLann.gbk and OUTDIR/<name>_pLann.csv. Set-up (git-ignored, under toolchains/plannotate/):
tools/setup_plannotate.py installs it (every download pinned). pLannotate itself is NOT modified; it is imported as
installed and three Windows incompatibilities are worked around here, in REA-Lab's own code:
  1. tempfile.NamedTemporaryFile() keeps the file open (locked) on Windows, so BLAST/DIAMOND/cmscan and cmd.exe's
     '>' cannot write to it -> files are created and closed at once in a private per-run folder removed afterwards;
  2. commands are split with shlex (POSIX rules), which eats Windows backslashes -> paths are given with '/';
  3. BLAST+, DIAMOND, ripgrep (official Windows builds) and Infernal's cmscan (built with the project MSYS2) are put
     on PATH for this process only;
  4. the Swiss-Prot name lookup runs `rg` through cmd.exe, whose 8191-character line limit is exceeded by plasmids
     with many protein hits -> the same search is run without the shell, patterns read from a file.
Privacy: BLAST+ usage reporting to NCBI is switched off (BLAST_USAGE_REPORT=false); no HTML map is written (the
pLannotate HTML loads Bokeh from a CDN). Nothing in an annotation run contacts the network.

Licence status of THIS file (audit of 22 December 2026): REA-Lab's own engine and web application never load
pLannotate -- there is no `import plannotate` anywhere under engine/ or applications/, and annotation is reached
only by running this script with pLannotate's own interpreter. This script, however, imports the GPL-3.0 modules
in-process and patches their internals, so it must be treated as a work combined with GPL-3.0 code, not as
"separate process, nothing embedded". Keep that boundary: code that has to touch pLannotate objects belongs here,
never in engine/. See THIRD_PARTY_NOTICES.md and library/adr/ADR-002.
"""
from __future__ import annotations

import os
import pathlib
import shlex
import shutil
import sys
import tempfile

def _short(p: pathlib.Path) -> pathlib.Path:
    """Windows 8.3 form of an existing path (ASCII, no spaces) where the volume keeps 8.3 names, else unchanged.
    pLannotate pastes its paths into command lines, so a folder like 'C:\\Users\\Ali Veli\\İndirilenler' breaks it."""
    import ctypes
    buf = ctypes.create_unicode_buffer(32768)
    n = ctypes.windll.kernel32.GetShortPathNameW(str(p), buf, len(buf))
    return pathlib.Path(buf.value) if 0 < n < len(buf) else p


ROOT = pathlib.Path(__file__).resolve().parents[1]
if " " in str(ROOT) or not str(ROOT).isascii():
    ROOT = _short(ROOT)
TOOLS = ROOT / "toolchains" / "plannotate"
PATHS = [TOOLS / "bin", TOOLS / "infernal" / "bin", ROOT / "toolchains" / "msys64" / "usr" / "bin"]

# Portable package (tools/build_portable.py): no venv; pLannotate's packages sit in their own folder and go in front
# of anything else on sys.path (the main REA-Lab packages pin different numpy/Biopython versions).
_SITE = TOOLS / "site-packages"
if _SITE.is_dir():
    import site
    _before = list(sys.path)
    site.addsitedir(str(_SITE))
    sys.path[:] = [x for x in sys.path if x not in _before] + _before


class _ClosedTempFile:
    """pLannotate only uses .name and .close() of its temporary files. On Windows an open handle blocks the external
    tools (and cmd.exe's '>' redirect) from writing them, so the file is created, closed at once and left for the
    per-run folder clean-up."""
    def __init__(self, *args, suffix="", prefix="tmp", dir=None, **kwargs):
        fd, self.name = tempfile.mkstemp(suffix=suffix, prefix=prefix, dir=dir or tempfile.tempdir)
        os.close(fd)

    def close(self):
        pass


class _SubprocessWin:
    """pLannotate looks Swiss-Prot names up with `rg -z "ID1|ID2|..." FILE > OUT` through the shell. With many hits
    that line exceeds cmd.exe's 8191-character limit and the lookup silently returns nothing. Same search, no shell:
    the alternatives go to a pattern file (`rg -f`, one regex per line = the same alternation)."""
    def __init__(self, real):
        self._real = real

    def __getattr__(self, name):
        return getattr(self._real, name)

    def call(self, cmd, *args, **kwargs):
        import re
        m = re.fullmatch(r'rg -z "(.*)" (\S+) > (\S+)', cmd) if isinstance(cmd, str) and kwargs.get("shell") else None
        if not m:
            return self._real.call(cmd, *args, **kwargs)
        pattern, src, out = m.groups()
        pat = out + ".patterns"
        pathlib.Path(pat).write_text("\n".join(pattern.split("|")) + "\n", encoding="utf-8")
        with open(out, "wb") as fh:
            return self._real.call(["rg", "-z", "-f", pat, src], stdout=fh)


def _prepare(workdir: pathlib.Path) -> None:
    if " " in str(ROOT) or " " in str(workdir):
        sys.exit("pLannotate cannot handle spaces in paths and this drive has no 8.3 short names: "
                 "move the REA-Lab folder to a path without spaces, e.g. C:\\REA-Lab")
    os.environ["PATH"] = os.pathsep.join([str(p) for p in PATHS] + [os.environ.get("PATH", "")])
    os.environ["BLAST_USAGE_REPORT"] = "false"
    tempfile.tempdir = str(workdir)
    tempfile.NamedTemporaryFile = _ClosedTempFile                                             # 1.
    import plannotate.annotate as ann
    import plannotate.resources as rsc
    ann.NamedTemporaryFile = rsc.NamedTemporaryFile = tempfile.NamedTemporaryFile
    split = shlex.split
    ann.shlex = type("shlex_win", (), {"split": staticmethod(lambda s: split(s.replace("\\", "/")))})   # 2.
    import subprocess
    ann.subprocess = _SubprocessWin(subprocess)                                                # 4.


def run(inp: str, outdir: str, linear: bool = False) -> dict:
    missing = [t for t in ("blastn", "diamond", "cmscan", "rg")
               if not shutil.which(t, path=os.pathsep.join(str(p) for p in PATHS))]
    if missing:
        sys.exit(f"missing tools {missing}: run tools/setup_plannotate.py")
    work = pathlib.Path(tempfile.mkdtemp(prefix="plann_", dir=_short(pathlib.Path(tempfile.gettempdir()))))
    try:
        _prepare(work)
        import plannotate.resources as rsc
        from plannotate.annotate import annotate
        if not rsc.databases_exist():
            sys.exit("pLannotate databases missing (toolchains/plannotate)")
        name, ext = rsc.get_name_ext(inp)
        seq = rsc.validate_file(inp, ext, max_length=float("inf"))
        df = annotate(seq, rsc.get_yaml_path(), linear, False)
        out = pathlib.Path(outdir)
        out.mkdir(parents=True, exist_ok=True)
        gbk = out / f"{name}_pLann.gbk"
        gbk.write_text(rsc.get_gbk(df, seq, linear), encoding="utf-8")
        csv = out / f"{name}_pLann.csv"
        rsc.get_clean_csv_df(df).to_csv(csv, index=False)
        return {"gbk": str(gbk), "csv": str(csv), "features": len(df)}
    finally:
        shutil.rmtree(work, ignore_errors=True)


def selftest(names: list[str] | None = None) -> dict:
    """Re-annotate pLannotate's bundled example plasmids and compare with the expected annotations that pLannotate's
    own test suite records (tests/test_data/example_fasta_annotations.json, produced on Linux by the authors)."""
    import json
    snap = json.loads((TOOLS / "testdata" / "example_fasta_annotations.json").read_text(encoding="utf-8"))["examples"]
    work = pathlib.Path(tempfile.mkdtemp(prefix="plann_", dir=_short(pathlib.Path(tempfile.gettempdir()))))
    try:
        _prepare(work)
        from Bio import SeqIO
        import plannotate.resources as rsc
        from plannotate.annotate import annotate
        fastas = pathlib.Path(rsc.__file__).parent / "data" / "fastas"
        result = {}
        for name in names or sorted(snap):
            seq = str(SeqIO.read(fastas / name, "fasta").seq)
            recs = json.loads(rsc.get_clean_csv_df(annotate(seq)).to_json(orient="records"))
            recs = [{k: (round(v, 6) if isinstance(v, float) else v) for k, v in r.items()} for r in recs]
            exp = snap[name]["annotations"]
            result[name] = {"expected": len(exp), "got": len(recs), "identical": recs == exp,
                            "features": sorted(r["Feature"] for r in recs),
                            "missing": sorted({r["Feature"] for r in exp} - {r["Feature"] for r in recs}),
                            "extra": sorted({r["Feature"] for r in recs} - {r["Feature"] for r in exp})}
        return result
    finally:
        shutil.rmtree(work, ignore_errors=True)


if __name__ == "__main__":
    if sys.argv[1:2] == ["--selftest"]:
        import json
        print(json.dumps(selftest(sys.argv[2:] or None)))
        sys.exit(0)
    args = [a for a in sys.argv[1:] if a != "--linear"]
    if len(args) != 2:
        sys.exit(__doc__)
    print(run(args[0], args[1], "--linear" in sys.argv))
