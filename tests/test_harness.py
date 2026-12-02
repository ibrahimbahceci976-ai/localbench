"""The implementation-validation harness must flag numeric errors, not just accept identical text."""
import pathlib
import sys

import pytest

from rea.backends import emboss as E
from rea.fsutil import ROOT

sys.path.insert(0, str(ROOT / "validation"))
pytestmark = [pytest.mark.emboss_bin,
              pytest.mark.skipif(not E.available("pepstats"), reason="EMBOSS reference binaries not built")]


def _module(tmp_path, body):
    p = tmp_path / "impl.py"
    p.write_text(body)
    return p


def test_harness_flags_wrong_and_accepts_numeric(tmp_path, monkeypatch):
    import compare_impl
    monkeypatch.setattr(compare_impl, "atomic_write_json", lambda *a, **k: None)
    gold = ROOT / "references/golden/emboss/pepstats"
    wrong = _module(tmp_path, f"""
import pathlib
G = pathlib.Path(r"{gold}")
def run(inputs, params):
    for m in G.glob("*/sequence.fasta"):
        if m.read_text() == inputs["sequence"]:
            t = (m.parent / "outfile.pepstats").read_text(encoding="latin-1")
            return {{"outfile": t.replace("Molecular weight = ", "Molecular weight = 1")}}
""")
    r = compare_impl.main("pepstats", wrong)
    assert r["wrong"] == r["cases"] and r["exact"] == 0
    spaced = _module(tmp_path, f"""
import pathlib, re
G = pathlib.Path(r"{gold}")
def run(inputs, params):
    for m in G.glob("*/sequence.fasta"):
        if m.read_text() == inputs["sequence"]:
            t = (m.parent / "outfile.pepstats").read_text(encoding="latin-1")
            return {{"outfile": t.replace("Residues = ", "Residues =  ")}}
""")
    r = compare_impl.main("pepstats", spaced)
    assert r["numeric"] == r["cases"]        # layout differs, every number identical
