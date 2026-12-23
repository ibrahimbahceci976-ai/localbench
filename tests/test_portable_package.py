"""What the distributable package may and may not contain.

The audit of 22 December 2026 found that the full portable zip carried two things THIRD_PARTY_NOTICES.md itself
says must stay out: pLannotate's SnapGene and FPbase database files (no stated licence) and research/state.db
(this machine's own research log, tracked by git and therefore swept up with every other tracked file).

These tests check the packaging rules without building the 500+ MB package: the ignore patterns, the databases.yml
trimming and the tracked-file list are all pure functions of the builder module, so they can be asserted directly.
"""
from __future__ import annotations

import importlib.util
import pathlib
import subprocess

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[1]
BUILDER = ROOT / "tools" / "build_full_portable.py"
PLANNOTATE_DBS = ROOT / "toolchains" / "plannotate" / "venv" / "Lib" / "site-packages" / "plannotate" / "data"


def _load_builder():
    """Import tools/build_full_portable.py by path; it is a script, not an installed module."""
    spec = importlib.util.spec_from_file_location("build_full_portable", BUILDER)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


BUILD = _load_builder()


def _ignored(names: list[str], ignore) -> set[str]:
    """What shutil.copytree would skip for a directory holding these names."""
    return set(ignore("ignored-dir", names))


# --- the unlicensed database compilations ---------------------------------------------------------------------

def test_snapgene_and_fpbase_files_are_skipped_but_rfam_and_swissprot_are_not():
    names = ["Rfam.cm", "Rfam.cm.i1f", "Rfam.clanin", "swissprot.dmnd", "swissprot.csv.gz",
             "snapgene.ndb", "snapgene.nhr", "snapgene.nsq", "snapgene.csv", "fpbase.dmnd", "fpbase.csv"]
    skipped = _ignored(names, BUILD.DB_SKIP)
    assert skipped == {"snapgene.ndb", "snapgene.nhr", "snapgene.nsq", "snapgene.csv", "fpbase.dmnd", "fpbase.csv"}


@pytest.mark.skipif(not PLANNOTATE_DBS.is_dir(), reason="pLannotate toolchain not installed on this machine")
def test_no_snapgene_or_fpbase_file_of_the_real_toolchain_survives_the_filter():
    """Run the filter over the installed database directories as they really are, not over a hand-written list."""
    for d in (PLANNOTATE_DBS / "BLAST_dbs", PLANNOTATE_DBS / "data"):
        names = sorted(p.name for p in d.iterdir())
        kept = set(names) - _ignored(names, BUILD.DB_SKIP)
        assert not [n for n in kept if n.startswith(("snapgene", "fpbase"))], f"{d} still packs: {sorted(kept)}"
        if d.name == "BLAST_dbs":                       # the permitted ones must still be there
            assert {"Rfam.cm", "swissprot.dmnd"} <= kept


def test_databases_yml_is_trimmed_to_the_packaged_databases():
    text = """---
Rfam:
  version: release 14.5
  parameters:
    - --cpu 1

fpbase:
  version: downloaded 2020-09-02
  parameters:
    - --id 75

swissprot:
  version: Release 2021_03
  details:
    compressed: True

snapgene:
  version: Downloaded 2021-07-23
  parameters:
    - -word_size 12
"""
    out = BUILD.trim_databases_yml(text)
    assert "Rfam:" in out and "swissprot:" in out
    assert "fpbase:" not in out and "snapgene:" not in out
    assert "--cpu 1" in out and "compressed: True" in out        # the kept blocks keep their settings
    assert "--id 75" not in out and "-word_size 12" not in out   # the dropped blocks go whole
    assert out.startswith("---")


@pytest.mark.skipif(not PLANNOTATE_DBS.is_dir(), reason="pLannotate toolchain not installed on this machine")
def test_trimming_the_real_databases_yml_leaves_only_installed_databases():
    src = (PLANNOTATE_DBS / "data" / "databases.yml").read_text(encoding="utf-8")
    out = BUILD.trim_databases_yml(src)
    keys = [ln.rstrip()[:-1] for ln in out.splitlines() if ln[:1].isalpha() and ln.rstrip().endswith(":")]
    assert keys == list(BUILD.KEEP_DBS)


# --- the researcher's own state database ----------------------------------------------------------------------

def test_state_db_is_not_tracked_by_git():
    """It changes on every run and holds one machine's job history; it is not source. backup.py snapshots it."""
    out = subprocess.run(["git", "-C", str(ROOT), "ls-files", "-z", "research/"],
                         capture_output=True, check=True).stdout.decode("utf-8")
    assert not [f for f in out.split("\0") if f.endswith((".db", ".db-wal", ".db-shm"))]


def test_state_db_would_be_left_out_even_if_it_were_tracked_again():
    assert "research/state.db" in BUILD.SKIP_TRACKED
    assert "research/state.db" not in BUILD.tracked_files()


def test_tracked_files_carries_the_source_it_should():
    tracked = BUILD.tracked_files()
    assert "applications/web/server.py" in tracked
    assert "THIRD_PARTY_NOTICES.md" in tracked
    assert "REA-Lab.bat" not in tracked          # the developer launcher, deliberately skipped


# --- the package explains what is missing -----------------------------------------------------------------------

def test_the_package_note_names_what_was_left_out_and_why():
    note = BUILD.DB_NOTE
    assert "snapgene" in note.lower() and "fpbase" in note.lower()
    assert "THIRD_PARTY_NOTICES" in note
    assert "Swiss-Prot" in note and "Rfam" in note
