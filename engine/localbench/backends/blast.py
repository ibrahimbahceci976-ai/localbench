"""NCBI BLAST+ backend: the single place in LocalBench that launches a BLAST+ program.

Why a wrapper instead of calling ``blastn`` directly from a tool:

* **Privacy.** BLAST+ 2.11 and later report usage to NCBI over the network unless usage reporting is
  switched off (``BLAST_PRIVACY`` in the distribution, NCBI Book NBK569851). Every launch here sets
  ``BLAST_USAGE_REPORT=false`` and runs with a minimal environment, so no proxy variable, no
  ``BLASTDB`` of the host and no usage ping can leak out of an otherwise offline program.
* **Locality.** The remote modes (``-remote``, ``-entrez_query``) send the query to NCBI. They are
  refused here, by inspection of the argument list, before a process is started: this package searches
  only databases it has just built from the user's own sequences.
* **Availability.** BLAST+ is a public-domain US Government work and is *not* redistributed with this
  repository. Its absence is a normal state, reported as a typed "unavailable" error with the exact
  directories that were searched, never as a crash.

Binaries are looked up in this order:

1. ``REA_BLAST_PREFIX`` (the directory holding the programs, or its parent),
2. ``references/ncbi-blast/bin`` (where a local install is expected; git-ignored),
3. ``toolchains/plannotate/bin`` and the unpacked NCBI archive under ``toolchains/plannotate/downloads``
   (the pLannotate toolchain already carries ``blastn`` and ``makeblastdb``),
4. ``PATH``.
"""
from __future__ import annotations

import os
import pathlib
import shutil
import subprocess
from typing import Optional

from ..fsutil import ROOT

EXE = ".exe" if os.name == "nt" else ""

#: Programs this wrapper is allowed to start. Anything else (``blast_formatter``, ``update_blastdb``…)
#: is not part of the offline search and is refused.
PROGRAMS = ("blastn", "blastp", "makeblastdb", "blastdbcmd")

#: Arguments that would make BLAST+ talk to NCBI. Checked before launch.
NETWORK_FLAGS = ("-remote", "-entrez_query", "-gilist_url", "-taxidlist_url")

#: Privacy / isolation environment applied to every launch. Only non-empty values: BLAST+ parses some of
#: its variables as numbers and refuses to start on an empty string ("Cannot convert string '' to Uint8"),
#: so the host's variables are *dropped* (see :data:`_KEEP_ENV`) rather than blanked.
PRIVACY_ENV = {
    "BLAST_USAGE_REPORT": "false",   # NCBI Book NBK569851: opt out of usage reporting
    "NCBI_DONT_USE_LOCAL_CONFIG": "1",
}

_KEEP_ENV = ("SYSTEMROOT", "WINDIR", "TEMP", "TMP", "PATH", "LANG", "LC_ALL")


class BlastUnavailable(RuntimeError):
    """BLAST+ is not installed where this machine can see it."""


class BlastFailed(RuntimeError):
    """A BLAST+ program ran and exited non-zero; ``stderr`` carries its own message."""

    def __init__(self, program: str, returncode: int, stderr: str):
        super().__init__(f"{program} exited with {returncode}: {stderr.strip()[:400]}")
        self.program, self.returncode, self.stderr = program, returncode, stderr.strip()


def search_paths() -> list[pathlib.Path]:
    """Directories searched for the programs, in order, as plain paths (for error messages)."""
    out: list[pathlib.Path] = []
    env = os.environ.get("REA_BLAST_PREFIX")
    if env:
        p = pathlib.Path(env)
        out += [p, p / "bin"]
    out.append(ROOT / "references" / "ncbi-blast" / "bin")
    out.append(ROOT / "toolchains" / "plannotate" / "bin")
    downloads = ROOT / "toolchains" / "plannotate" / "downloads"
    if downloads.is_dir():
        out += sorted(d / "bin" for d in downloads.glob("ncbi-blast-*") if (d / "bin").is_dir())
    return out


def find(program: str) -> Optional[pathlib.Path]:
    """Full path of `program`, or None. Only the programs in :data:`PROGRAMS` are resolved."""
    if program not in PROGRAMS:
        raise ValueError(f"program {program!r} is not part of the offline BLAST interface")
    for d in search_paths():
        cand = d / f"{program}{EXE}"
        if cand.is_file():
            return cand
    found = shutil.which(program)
    return pathlib.Path(found) if found else None


def available(program: str = "blastn") -> bool:
    return find(program) is not None


def require(program: str) -> pathlib.Path:
    exe = find(program)
    if exe is None:
        where = ", ".join(str(p) for p in search_paths())
        raise BlastUnavailable(
            f"{program} not found. NCBI BLAST+ is not shipped with LocalBench; install it (public domain, "
            f"ftp.ncbi.nlm.nih.gov/blast/executables/blast+) and put it in one of: {where}, "
            f"or set REA_BLAST_PREFIX.")
    return exe


def environment() -> dict:
    """Minimal environment with usage reporting off and the host's BLAST configuration ignored.

    ``BLASTDB``, ``BLASTDB_LMDB_MAP_SIZE``, proxy settings and everything else of the host are simply not
    passed on, so no database or network setting of this machine can reach the search.
    """
    env = {k: v for k, v in os.environ.items() if k.upper() in _KEEP_ENV}
    env.update(PRIVACY_ENV)
    return env


def version(program: str = "blastn") -> Optional[str]:
    """``"2.17.0+"`` or None when the program is missing / unreadable."""
    exe = find(program)
    if exe is None:
        return None
    try:
        r = subprocess.run([str(exe), "-version"], capture_output=True, text=True, encoding="utf-8",
                           env=environment(), timeout=60)
    except (OSError, subprocess.SubprocessError):
        return None
    for line in (r.stdout or "").splitlines():
        if line.lower().startswith(f"{program}:"):
            return line.split(":", 1)[1].strip()
    return None


def status() -> dict:
    """What the UI and the evidence record report about this machine's BLAST+ installation."""
    exe = find("blastn")
    return {
        "available": exe is not None and find("makeblastdb") is not None,
        "version": version("blastn"),
        "programs": {p: (str(find(p)) if find(p) else None) for p in PROGRAMS},
        "searched": [str(p) for p in search_paths()],
        "usage_report": "disabled (BLAST_USAGE_REPORT=false)",
        "network": "refused (-remote and -entrez_query are rejected before launch)",
    }


def run(program: str, args: list[str], cwd: pathlib.Path, timeout: float = 300.0) -> str:
    """Run `program` with `args` inside `cwd` and return its stdout.

    The argument list is checked for network modes first; a non-zero exit becomes :class:`BlastFailed`.
    """
    exe = require(program)
    bad = [a for a in args if a.split("=", 1)[0] in NETWORK_FLAGS]
    if bad:
        raise ValueError(f"network mode refused: {', '.join(bad)}; this interface searches local "
                         f"databases only")
    try:
        r = subprocess.run([str(exe)] + [str(a) for a in args], cwd=str(cwd), capture_output=True,
                           text=True, encoding="utf-8", env=environment(), timeout=timeout)
    except subprocess.TimeoutExpired:
        raise BlastFailed(program, -1, f"timed out after {timeout:.0f} s")
    except OSError as e:
        raise BlastFailed(program, -1, str(e))
    if r.returncode != 0:
        raise BlastFailed(program, r.returncode, r.stderr or "")
    return r.stdout or ""


def make_db(fasta_name: str, db_name: str, dbtype: str, cwd: pathlib.Path, title: str = "localbench") -> str:
    """Build a BLAST database from a FASTA file that already lies in `cwd`. Returns makeblastdb's log."""
    if dbtype not in ("nucl", "prot"):
        raise ValueError("dbtype must be 'nucl' or 'prot'")
    return run("makeblastdb", ["-in", fasta_name, "-dbtype", dbtype, "-out", db_name, "-title", title,
                               "-parse_seqids", "-hash_index"], cwd)
