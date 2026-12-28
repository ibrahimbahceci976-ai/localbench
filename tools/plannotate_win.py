"""Run pLannotate (automatic plasmid annotation, GPL-3.0) on Windows, fully offline.

    toolchains\\plannotate\\venv\\Scripts\\python.exe tools\\plannotate_win.py INPUT.(fasta|gb) OUTDIR [--linear]

Writes OUTDIR/<name>_pLann.gbk and OUTDIR/<name>_pLann.csv. Set-up (git-ignored, under toolchains/plannotate/):
tools/setup_plannotate.py installs it (every download pinned). pLannotate itself is NOT modified; it is imported as
installed and three Windows incompatibilities are worked around here, in LocalBench's own code:
  1. tempfile.NamedTemporaryFile() keeps the file open (locked) on Windows, so BLAST/DIAMOND/cmscan and cmd.exe's
     '>' cannot write to it -> files are created and closed at once in a private per-run folder removed afterwards;
  2. commands are split with shlex (POSIX rules), which eats Windows backslashes -> paths are given with '/';
  3. BLAST+, DIAMOND, ripgrep (official Windows builds) and Infernal's cmscan (built with the project MSYS2) are put
     on PATH for this process only;
  4. the Swiss-Prot name lookup runs `rg` through cmd.exe, whose 8191-character line limit is exceeded by plasmids
     with many protein hits -> the same search is run without the shell, patterns read from a file.
Privacy: BLAST+ usage reporting to NCBI is switched off (BLAST_USAGE_REPORT=false); no HTML map is written (the
pLannotate HTML loads Bokeh from a CDN). Nothing in an annotation run contacts the network.

Licence status of THIS file (audit of 22 December 2026): LocalBench's own engine and web application never load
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
# of anything else on sys.path (the main LocalBench packages pin different numpy/Biopython versions).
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


def _lookup_swissprot_gz(pattern: str, src: str | pathlib.Path, out: str | pathlib.Path) -> int:
    """Pure-Python replacement for pLannotate's `rg -z "ID1|ID2|..." swissprot.csv.gz > OUT`.

    Avoids both cmd.exe's 8191-character line limit and ripgrep's external `gzip.exe` dependency (which is not
    bundled in the portable package, causing `rg -z` to fail silently with raw accession IDs and blank descriptions).
    """
    import gzip
    import re

    tokens = [t for t in pattern.split("|") if t]
    opener = gzip.open if str(src).lower().endswith(".gz") else open
    if not tokens:
        pathlib.Path(out).write_bytes(b"")
        return 0

    # Plain UniProt accession list (the normal pLannotate call): exact first-column byte lookup (~2s on 27 MB .gz).
    if all(re.fullmatch(r"[A-Za-z0-9_.-]+", t) for t in tokens):
        targets = {t.encode("utf-8") for t in tokens}
        with opener(src, "rb") as fin, open(out, "wb") as fout:
            for line in fin:
                if line.split(b",", 1)[0] in targets:
                    fout.write(line)
        return 0

    rx = re.compile(pattern.encode("utf-8"))
    with opener(src, "rb") as fin, open(out, "wb") as fout:
        for line in fin:
            if rx.search(line):
                fout.write(line)
    return 0


class _SubprocessWin:
    """Intercept pLannotate's `rg -z "ID1|ID2|..." FILE > OUT` shell call and execute it with Python's gzip."""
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
        return _lookup_swissprot_gz(pattern, src, out)


def _prepare(workdir: pathlib.Path) -> None:
    if " " in str(ROOT) or " " in str(workdir):
        sys.exit("pLannotate cannot handle spaces in paths and this drive has no 8.3 short names: "
                 "move the LocalBench folder to a path without spaces, e.g. C:\\LocalBench")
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


def _trimmed_warning(dbs: list[str]) -> str | None:
    if sorted(dbs) == sorted(ALL_DATABASES):
        return None
    missing_dbs = [d for d in ALL_DATABASES if d.lower() not in {x.lower() for x in dbs}]
    return (
        f"UYARI: yalnizca su veri tabanlari kurulu: {', '.join(dbs)}. "
        f"Eksik: {', '.join(missing_dbs)}. "
        "Yaygin plazmit omurgasi ozelliklerinin bir kismi (ori, direnc genleri, floresan proteinler) "
        "bulunamayabilir; bkz. toolchains\\plannotate\\VERI-TABANLARI.txt"
    )


def run(inp: str, outdir: str, linear: bool = False, yaml_path: str | None = None) -> dict:
    missing = [t for t in ("blastn", "diamond", "cmscan")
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
        yp = yaml_path or os.environ.get("REA_PLANNOTATE_YAML") or rsc.get_yaml_path()
        dbs = installed_databases(yp)
        name, ext = rsc.get_name_ext(inp)
        seq = rsc.validate_file(inp, ext, max_length=float("inf"))
        df = annotate(seq, yp, linear, False)
        out = pathlib.Path(outdir)
        out.mkdir(parents=True, exist_ok=True)
        gbk = out / f"{name}_pLann.gbk"
        gbk.write_text(rsc.get_gbk(df, seq, linear), encoding="utf-8")
        csv = out / f"{name}_pLann.csv"
        rsc.get_clean_csv_df(df).to_csv(csv, index=False)
        warn = _trimmed_warning(dbs)
        if warn:
            # Printed after annotate() so it is not buried in Streamlit's ScriptRunContext stderr lines.
            print(warn, file=sys.stderr)
        return {"gbk": str(gbk), "csv": str(csv), "features": len(df), "databases": dbs}
    finally:
        shutil.rmtree(work, ignore_errors=True)


# pLannotate's own four search databases. A LocalBench package carries only the openly licensed two, so an
# annotation run there finds fewer features -- and the expected results shipped with pLannotate were produced with
# all four. Comparing a trimmed install against the full expectation set fails for a reason that is not a bug, so
# the expectations are filtered to the databases that are actually installed, and both numbers are reported.
ALL_DATABASES = ("Rfam", "snapgene", "swissprot", "fpbase")
OPEN_DATABASES = ("Rfam", "swissprot")


def yaml_database_names(text: str) -> list[str]:
    """Top-level keys of pLannotate's databases.yml: the databases this install will search."""
    names = []
    for line in text.splitlines():
        if not line[:1].strip() or line.lstrip().startswith("#") or ":" not in line:
            continue
        name = line.split(":", 1)[0].strip().strip("\"'")
        if name:
            names.append(name)
    return names


OPEN2DB_GOLDEN_REL = pathlib.Path("tools") / "testdata" / "plannotate_open2db_annotations.json"


def installed_databases(yaml_path: str | pathlib.Path | None = None) -> list[str]:
    if yaml_path is None:
        import plannotate.resources as rsc
        yaml_path = rsc.get_yaml_path()
    return yaml_database_names(pathlib.Path(yaml_path).read_text(encoding="utf-8"))


def expected_for(annotations: list[dict], databases) -> list[dict]:
    """Filter an annotation list to the named databases (kept for pure-helper compatibility).

    Note: filtering a 4-DB run to Rfam+swissprot does NOT equal an actual 2-DB run because priority-1 SnapGene/FPbase
    hits shadow overlapping priority-2/3 Swiss-Prot/Rfam hits; trimmed installs therefore compare against a genuine
    2-DB golden file produced by running pLannotate with Rfam+swissprot only.
    """
    have = {str(d).lower() for d in databases}
    return [a for a in annotations if str(a.get("database", "")).lower() in have]


def _expectation_file(trimmed: bool) -> pathlib.Path:
    if trimmed:
        for cand in (
            TOOLS / "testdata" / "example_fasta_annotations_open2db.json",
            ROOT / OPEN2DB_GOLDEN_REL,
        ):
            if cand.is_file():
                return cand
        raise FileNotFoundError("2-DB open expectation file not found (example_fasta_annotations_open2db.json)")
    return TOOLS / "testdata" / "example_fasta_annotations.json"


def selftest(names: list[str] | None = None, yaml_path: str | None = None) -> dict:
    """Re-annotate pLannotate's bundled example plasmids and compare with the matching golden expectation set.

    Full 4-DB dev installs compare against pLannotate's upstream example_fasta_annotations.json.
    Trimmed 2-DB installs (Rfam + swissprot only) compare against the genuine 2-DB golden file generated without
    SnapGene or FPbase (which carries zero SnapGene/FPbase records).
    """
    import json
    work = pathlib.Path(tempfile.mkdtemp(prefix="plann_", dir=_short(pathlib.Path(tempfile.gettempdir()))))
    try:
        _prepare(work)
        from Bio import SeqIO
        import plannotate.resources as rsc
        from plannotate.annotate import annotate
        yp = yaml_path or os.environ.get("REA_PLANNOTATE_YAML") or rsc.get_yaml_path()
        dbs = installed_databases(yp)
        trimmed = sorted(d.lower() for d in dbs) != sorted(d.lower() for d in ALL_DATABASES)
        exp_path = _expectation_file(trimmed)
        snap = json.loads(exp_path.read_text(encoding="utf-8"))["examples"]
        fastas = pathlib.Path(rsc.__file__).parent / "data" / "fastas"
        plasmids = {}
        for name in names or sorted(snap):
            seq = str(SeqIO.read(fastas / name, "fasta").seq)
            recs = json.loads(rsc.get_clean_csv_df(annotate(seq, yp)).to_json(orient="records"))
            recs = [{k: (round(v, 6) if isinstance(v, float) else v) for k, v in r.items()} for r in recs]
            exp = snap[name]["annotations"]
            full_count = int(snap[name].get("full_4db_count", len(exp)))
            plasmids[name] = {
                "expected": len(exp),
                "expected_full": full_count,
                "got": len(recs),
                "identical": recs == exp,
                "identical_full": (recs == exp) if not trimmed else False,
                "features": sorted(r["Feature"] for r in recs),
                "missing": sorted({r["Feature"] for r in exp} - {r["Feature"] for r in recs}),
                "extra": sorted({r["Feature"] for r in recs} - {r["Feature"] for r in exp}),
            }
        return {
            "databases": dbs,
            "trimmed": trimmed,
            "expectation_file": exp_path.name,
            "plasmids": plasmids,
        }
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
