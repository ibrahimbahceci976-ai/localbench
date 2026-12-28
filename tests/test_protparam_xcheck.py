"""Independent cross-check of pepstats/iep golden outputs (no EMBOSS binary needed).

The stdlib charge model must reproduce every in-scope golden pI and pepstats Charge.
The Biopython part (MW, A280) only runs when Biopython is installed; pI differences
against ProtParam are pK-table differences and are reported, not asserted.
"""
import pathlib
import sys

import pytest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "validation"))
import protparam_crosscheck as xc  # noqa: E402

RES = xc.run()
IDS = [f"{r['tool']}/{r['case']}/{r['sequence']}" for r in RES["rows"]]


@pytest.mark.parametrize("row", RES["rows"], ids=IDS)
def test_model_reproduces_golden_pi(row):
    assert row["model"]["pi_ok"], (row["golden"]["isoelectric_point"], row["model"]["isoelectric_point"])


@pytest.mark.parametrize("row", [r for r in RES["rows"] if r["tool"] == "pepstats"],
                         ids=[i for i, r in zip(IDS, RES["rows"]) if r["tool"] == "pepstats"])
def test_model_reproduces_pepstats_charge(row):
    assert row["model"]["charge_ok"], (row["golden"]["charge"], row["model"]["charge"])


def test_charge_curve_matches_iep_golden():
    """Full titration curve of a golden iep run, not just the root."""
    from rea import parsers
    d = xc.GOLDEN / "iep" / "ubiquitin_step01"
    seq = xc.read_fasta(d / "sequence.fasta")[0][1]
    curve = parsers.iep((d / "outfile.iep").read_text())[0]["curve"]
    assert len(curve) > 100
    for p in curve:
        assert xc.net_charge(seq, p["ph"]) == pytest.approx(p["charge"], abs=0.006)


def test_biopython_mw_and_extinction():
    pytest.importorskip("Bio")
    checked = 0
    for r in RES["rows"]:
        b = r["biopython"]
        if r["tool"] != "pepstats" or not b or "error" in b:
            continue
        assert b["mw_ok"], (r["case"], r["golden"]["molecular_weight"], b["molecular_weight"])
        assert b["a280_ok"], (r["case"], r["golden"]["a280_reduced"], b["a280_reduced"])
        checked += 1
    assert checked >= 7
