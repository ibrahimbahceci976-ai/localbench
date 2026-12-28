"""examples/manifest.json: the one catalogue of example data sets (localbench.examples).

Adding an example must stay a two-step job (file + one manifest record), so these tests check the
manifest against the files on disk instead of against a list repeated here.
"""
from __future__ import annotations

import json

import pytest

from localbench import examples as ex
from localbench import seqio

CAT = ex.load()
# the interface opens these three by name (app.js launcher and the "add a sequence" menu); renaming one
# without updating app.js would silently break the starters, so they are pinned here
UI_KEYS = {"lysozyme_human": ("sequence",), "ubiquitin": ("sequence",), "lysozyme_pair": ("asequence", "bsequence")}
STANDARD = set("ACDEFGHIKLMNPQRSTVWY")   # the twenty amino acids; a stop or an ambiguity code is not one
SHORTEST_WINDOW = 9                      # pepinfo's default window: a shorter sequence cannot be scanned


def test_every_manifest_file_exists_and_is_readable():
    for eid, rec in CAT.items():
        assert rec["files"], eid
        for name, relpath in rec["files"].items():
            assert (ex.DIR / relpath).is_file(), f"{eid}: {relpath}"
            assert rec["inputs"][name].strip(), f"{eid}: {relpath} is empty"


def test_ids_and_kinds_are_valid():
    data = json.loads(ex.MANIFEST.read_text(encoding="utf-8"))
    ids = [r["id"] for r in data["examples"]]
    assert len(ids) == len(set(ids)) == len(CAT)
    assert all(r["kind"] in ex.KINDS for r in CAT.values())
    assert all(r["label"] and r["note"] and r["source"] for r in CAT.values()), "every record is documented"


def test_interface_keys_are_stable():
    for eid, names in UI_KEYS.items():
        assert eid in CAT, f"app.js opens '{eid}' by name"
        assert tuple(sorted(CAT[eid]["files"])) == tuple(sorted(names))


def test_starters_are_real_sequences_not_scenarios():
    starters = [r for r in CAT.values() if r["starter"]]
    assert starters, "the launcher needs at least one starter"
    for r in starters:
        assert not r["scenario"], f"{r['id']}: a deliberately broken input must not be a starting point"
        for name, text in r["inputs"].items():
            recs = seqio.parse_fasta(text)
            seqio.check_alphabet(recs, "protein" if r["kind"] == "protein" else "nucleotide")


def test_scenario_inputs_are_not_ordinary_sequences():
    """A scenario earns its name: something about it has to be out of the ordinary.

    Not every scenario is refused by the parser. The warning cases (internal stop, ambiguity codes)
    parse on purpose - what makes them scenarios is a residue outside the standard twenty. What the
    expected outcome of each one is, is checked against the protocol pack in test_protocols.py.
    """
    scenarios = [x for x in CAT.values() if x["scenario"]]
    assert scenarios, "the catalogue needs the deliberate failure cases"
    for r in scenarios:
        assert not r["starter"], f"{r['id']}: a scenario is never a starting point"
        odd = ["kind"] if r["kind"] == "mixed" else []     # protein + DNA pair: refused by the tool
        for text in r["inputs"].values():
            try:
                recs = seqio.parse_fasta(text)
                seqio.check_alphabet(recs, "protein" if r["kind"] == "protein" else "nucleotide")
            except ValueError:
                odd.append("refused")
                continue
            if any(set(seq.upper()) - STANDARD for _, seq in recs):
                odd.append("non-standard residue")
            if any(len(seq) < SHORTEST_WINDOW for _, seq in recs):
                odd.append("too short to scan")
        assert odd, f"{r['id']} is marked as a scenario but nothing is out of the ordinary about it"


def test_measured_counts_come_from_the_files():
    h = CAT["lysozyme_human"]["stats"]["sequence"]
    assert (h["records"], h["residues"]) == (1, 148)
    assert CAT["multi_protein"]["stats"]["sequence"]["records"] == 3
    assert CAT["dna_orf"]["stats"]["sequence"]["residues"] == 285
    # an unparseable scenario file reports no counts instead of failing the catalogue
    assert CAT["err_empty"]["stats"]["sequence"]["records"] is None


def test_by_files_maps_a_run_back_to_its_example():
    key = (("sequence", "protein/01_lizozim_insan.fasta"),)
    assert ex.by_files(CAT)[key] == "lysozyme_human"


def test_broken_manifest_is_reported_with_the_path(tmp_path, monkeypatch):
    bad = tmp_path / "manifest.json"
    bad.write_text(json.dumps({"schema": ex.SCHEMA, "examples": [
        {"id": "x", "label": "X", "kind": "protein", "inputs": {"sequence": "yok/olmayan.fasta"}}]}), encoding="utf-8")
    monkeypatch.setattr(ex, "MANIFEST", bad)
    monkeypatch.setattr(ex, "DIR", tmp_path)
    with pytest.raises(ex.ExampleError) as e:
        ex.load()
    assert "olmayan.fasta" in str(e.value)


def test_example_outside_the_examples_directory_is_refused(tmp_path, monkeypatch):
    bad = tmp_path / "manifest.json"
    bad.write_text(json.dumps({"schema": ex.SCHEMA, "examples": [
        {"id": "x", "label": "X", "kind": "protein", "inputs": {"sequence": "../gizli.fasta"}}]}), encoding="utf-8")
    monkeypatch.setattr(ex, "MANIFEST", bad)
    monkeypatch.setattr(ex, "DIR", tmp_path / "examples")
    (tmp_path / "examples").mkdir()
    (tmp_path / "gizli.fasta").write_text(">x\nMKV\n", encoding="utf-8")
    with pytest.raises(ex.ExampleError) as e:
        ex.load()
    assert "outside" in str(e.value)
