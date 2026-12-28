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
    assert "LocalBench.bat" not in tracked          # the developer launcher, deliberately skipped


# --- the package explains what is missing -----------------------------------------------------------------------

def test_the_package_note_names_what_was_left_out_and_why():
    note = BUILD.DB_NOTE
    assert "snapgene" in note.lower() and "fpbase" in note.lower()
    assert "THIRD_PARTY_NOTICES" in note
    assert "Swiss-Prot" in note and "Rfam" in note


# --- second audit (23 December 2026, Important #2): the same files inside an archive ---------------------------
# DB_SKIP only filters file names while copying, so the pLannotate source tarball carried snapgene.csv and
# fpbase.csv into the package although BENI OKU.txt said they were not there. These tests pin both halves of the
# fix: the archive is repacked without them, and a check that reads inside archives runs after the package is
# written. The 534 MB package itself is not built here; both are pure functions of a directory tree.

def test_a_data_file_is_recognised_but_biopythons_snapgene_reader_is_not():
    for name in ("snapgene.csv", "fpbase.csv", "snapgene.nin", "data/data/SnapGene.CSV", r"x\y\fpbase.dmnd"):
        assert BUILD.forbidden_name(name), name
    for name in ("Bio/SeqIO/SnapGeneIO.py", "snapgene_reader.py", "notes-about-fpbase.txt", "swissprot.csv.gz"):
        assert not BUILD.forbidden_name(name), name


def _tar(path, names, data=b"x"):
    import io
    import tarfile
    with tarfile.open(path, "w:gz") as t:
        for n in names:
            info = tarfile.TarInfo(n)
            info.size = len(data)
            t.addfile(info, io.BytesIO(data))


def test_the_source_archive_is_repacked_without_the_unlicensed_tables(tmp_path):
    import tarfile
    (tmp_path / "pkg").mkdir()
    src, dst = tmp_path / "src.tar.gz", tmp_path / "pkg" / "dst.tar.gz"
    _tar(src, ["p/LICENSE", "p/plannotate/annotate.py", "p/plannotate/data/data/snapgene.csv",
               "p/plannotate/data/data/fpbase.csv", "p/plannotate/data/data/swissprot.csv.gz"])
    dropped = BUILD.strip_source_archive(src, dst)
    assert dropped == ["p/plannotate/data/data/snapgene.csv", "p/plannotate/data/data/fpbase.csv"]
    with tarfile.open(dst) as t:
        names = t.getnames()
        assert names == ["p/LICENSE", "p/plannotate/annotate.py", "p/plannotate/data/data/swissprot.csv.gz"]
        assert t.extractfile("p/LICENSE").read() == b"x"          # the kept members keep their content
    assert BUILD.audit_package(tmp_path / "pkg") == []            # and the stripped copy passes the audit
    assert BUILD.audit_package(tmp_path) != []                    # while the original would have failed it


def test_the_audit_finds_the_files_loose_and_inside_archives(tmp_path):
    import zipfile as _zip
    (tmp_path / "toolchains").mkdir()
    (tmp_path / "toolchains" / "snapgene.nin").write_bytes(b"blast index")
    _tar(tmp_path / "source.tar.gz", ["p/plannotate/data/data/fpbase.csv"])
    with _zip.ZipFile(tmp_path / "extra.zip", "w") as z:
        z.writestr("deep/snapgene.csv", "a,b\n")
    (tmp_path / "harmless.txt").write_text("fpbase is mentioned here")
    hits = BUILD.audit_package(tmp_path)
    assert hits == ["extra.zip!deep/snapgene.csv", "source.tar.gz!p/plannotate/data/data/fpbase.csv",
                    "toolchains/snapgene.nin"]


def test_a_clean_tree_passes_and_an_unreadable_archive_is_reported_not_ignored(tmp_path):
    (tmp_path / "ok.txt").write_text("nothing to see")
    assert BUILD.audit_package(tmp_path) == []
    (tmp_path / "broken.tar.gz").write_bytes(b"this is not a tar archive")
    hits = BUILD.audit_package(tmp_path)
    assert len(hits) == 1 and hits[0].startswith("broken.tar.gz!<okunamadi:")


def test_the_source_note_states_the_removal_and_where_the_pristine_archive_is():
    note = BUILD.SOURCE_NOTE
    assert "fa77888f929db3a240ebf49c4266318953601029" in note and "github.com/barricklab/pLannotate" in note
    assert "CIKARILMISTIR" in note and "GPL-3.0" in note
    assert "{dropped}" in note and "{name}" in note               # the real names are filled in at build time


# --- the databases.yml trimming cannot fail quietly any more (23 December 2026, Small #1) ----------------------

def test_trimming_recognises_a_quoted_key_a_comment_and_an_inline_value():
    text = ('---\n"snapgene":  # no licence stated\n  version: 1\n'
            'Rfam: # release 14.5\n  version: 2\n'
            "swissprot:\n  version: 3\n'fpbase': {version: 4}\n")
    out = BUILD.trim_databases_yml(text)
    assert "snapgene" not in out and "fpbase" not in out
    assert "version: 2" in out and "version: 3" in out


def test_trimming_stops_the_build_when_a_database_it_must_keep_is_not_there():
    with pytest.raises(ValueError, match="layout changed"):
        BUILD.trim_databases_yml("---\nRfam:\n  version: 1\nsnapgene:\n  version: 2\n")
    with pytest.raises(ValueError, match="layout changed"):
        BUILD.trim_databases_yml("---\n# every key indented, so nothing matches\n  Rfam:\n    version: 1\n")


# --- PR #7 audit: Important #2 (OpenCloning URL catalog allowlist), Important #4 (testdata), Small #1 (archives)

def test_mit_opencloning_url_catalog_is_exempt_only_at_its_exact_path(tmp_path):
    ok = tmp_path / "python313" / "Lib" / "site-packages" / "opencloning" / "catalogs" / "snapgene.yaml"
    ok.parent.mkdir(parents=True)
    ok.write_text("pUC19: https://example.test/puc19\n", encoding="utf-8")
    assert BUILD.audit_package(tmp_path) == []

    # Same filename anywhere else must STILL be caught.
    bad = tmp_path / "toolchains" / "snapgene.yaml"
    bad.parent.mkdir(parents=True)
    bad.write_text("not allowed here\n", encoding="utf-8")
    assert BUILD.audit_package(tmp_path) == ["toolchains/snapgene.yaml"]


def test_audit_catches_extended_archive_formats_nested_archives_and_prefixed_data_names(tmp_path):
    import io as _io
    import tarfile as _tarfile
    import zipfile as _zip

    # Prefixed and directory-nested data names (while keeping .py/.txt safe)
    assert BUILD.forbidden_name("snapgene_features.csv")
    assert BUILD.forbidden_name("snapgene/ozellik.csv")
    assert BUILD.forbidden_name("data/fpbase/table.tsv")
    assert not BUILD.forbidden_name("snapgene_reader.py")

    # .whl, .egg, .jar, .tar, .tar.bz2, .tar.xz
    for ext in (".whl", ".egg", ".jar"):
        with _zip.ZipFile(tmp_path / f"pkg{ext}", "w") as z:
            z.writestr("inner/snapgene_features.csv", "x")
    for ext, mode in ((".tar", "w"), (".tar.bz2", "w:bz2"), (".tar.xz", "w:xz")):
        with _tarfile.open(tmp_path / f"arc{ext}", mode) as t:
            info = _tarfile.TarInfo("fpbase/items.json")
            info.size = 2
            t.addfile(info, _io.BytesIO(b"{}"))

    # Nested archive: .tar.gz inside .zip
    inner_buf = _io.BytesIO()
    with _tarfile.open(fileobj=inner_buf, mode="w:gz") as t:
        info = _tarfile.TarInfo("deep/snapgene.csv")
        info.size = 1
        t.addfile(info, _io.BytesIO(b"a"))
    with _zip.ZipFile(tmp_path / "outer.zip", "w") as z:
        z.writestr("nested.tar.gz", inner_buf.getvalue())

    hits = BUILD.audit_package(tmp_path)
    assert "pkg.whl!inner/snapgene_features.csv" in hits
    assert "pkg.egg!inner/snapgene_features.csv" in hits
    assert "pkg.jar!inner/snapgene_features.csv" in hits
    assert "arc.tar!fpbase/items.json" in hits
    assert "arc.tar.bz2!fpbase/items.json" in hits
    assert "arc.tar.xz!fpbase/items.json" in hits
    assert "outer.zip!nested.tar.gz!deep/snapgene.csv" in hits


def test_audit_catches_snapgene_or_fpbase_records_inside_testdata_json_and_csv(tmp_path):
    import json as _json

    td = tmp_path / "toolchains" / "plannotate" / "testdata"
    td.mkdir(parents=True)
    # Clean 2-DB golden file must pass
    clean = ROOT / "tools" / "testdata" / "plannotate_open2db_annotations.json"
    assert clean.is_file(), "2-DB golden file must exist in tools/testdata"
    (td / "example_fasta_annotations_open2db.json").write_text(clean.read_text(encoding="utf-8"), encoding="utf-8")
    assert BUILD.audit_package(tmp_path) == []

    # Leaked SnapGene record in JSON or CSV must fail
    (td / "leak.json").write_text(_json.dumps({"examples": {"x.fa": {"annotations": [{"database": "snapgene"}]}}}), encoding="utf-8")
    (td / "leak.csv").write_text("sseqid,db,Feature\naraC,snapgene,araC\n", encoding="utf-8")
    hits = BUILD.audit_package(tmp_path)
    assert any("leak.json" in h for h in hits)
    assert any("leak.csv" in h for h in hits)
