"""Regression tests for the 2026-11-29 technical audit (see VALIDATION_REPORT.md, section 'Hata senaryoları')."""
import json
import re
import pathlib

import pytest

from localbench import seqio
from localbench.backends import emboss as E
from localbench.fsutil import ROOT
from localbench.jobs import JobManager

import exports

GOLD = ROOT / "references" / "golden" / "emboss"
LYS = (ROOT / "validation" / "emboss" / "inputs" / "lysozyme_human.fasta").read_text()
DNA = "ATGGCTAGCAAAGGAGAAGAACTTTTCACTGGAGTTGTCCCAATTCTTGTTGAATTAGATGGTGATGTTAATGGGCACAAATTTTCTGTC"


# ---------------------------------------------------------------- classification (pure)
@pytest.mark.parametrize("seq,expected", [
    (DNA, True),
    (DNA.replace("T", "U"), True),                                   # RNA
    (DNA[:45] + "RYKMSW" + DNA[51:], True),                          # 6 IUPAC codes in 90 nt (93 % ACGTN)
    ("ATGCGTACGTAA", False),                                         # < 20: ambiguous, not classified
    ("MKALIVLGLVLLSVTVQGKVFERCELARTLKRLGMDGYRG", False),             # protein
    ("GATTACAGATTACAGATTACAEEE", False),                            # E is not a nucleotide code
    ("ACGTRYKMSWBDHVACGTRYKM", False),                               # nucleotide letters but < 90 % ACGTUN
])
def test_looks_nucleotide(seq, expected):
    assert seqio.looks_nucleotide(seq) is expected


def test_alphabet_warnings():
    recs = [("a", "MKV*LAAG*")]
    w = seqio.check_alphabet(recs, "protein")
    assert any("internal stop" in x for x in w)
    assert not seqio.check_alphabet([("t", "MKVLAAGIW*")], "protein")          # terminal stop is fine
    w = seqio.check_alphabet([("x", "MKBZXJAVLL")], "protein")
    assert any("4 ambiguous" in x for x in w)
    w = seqio.check_alphabet([("d", DNA[:40] + "RRYY" + DNA[44:])], "protein")
    assert any("looks like DNA/RNA" in x for x in w)
    for bad in ("MKV-LA", "MKV.LA", "MKV?LA", "MKVİLA"):
        with pytest.raises(ValueError, match="invalid characters"):
            seqio.check_alphabet(seqio.parse_fasta(bad), "protein")


@pytest.mark.parametrize("text,msg", [("   ", "empty"), (">x\n", "is empty")])
def test_empty_inputs_rejected(text, msg):
    with pytest.raises(ValueError, match=msg):
        seqio.parse_fasta(text)


# ---------------------------------------------------------------- engine-level rules (no EMBOSS run needed)
@pytest.fixture(scope="module")
def jm():
    return JobManager(workers=1)


def test_pepinfo_window_longer_than_sequence_is_rejected(jm):
    with pytest.raises(ValueError, match="hydropathy window \\(9\\)"):
        jm.configure("emboss.pepinfo", {}, {"sequence": "MKVLA"})
    with pytest.raises(ValueError, match="hydropathy window \\(200\\)"):
        jm.configure("emboss.pepinfo", {"hwindow": 200}, {"sequence": LYS})
    assert jm.configure("emboss.pepinfo", {"hwindow": 5}, {"sequence": "MKVLA"})["config"]


@pytest.mark.parametrize("tool", ["emboss.needle", "emboss.water"])
def test_protein_vs_dna_alignment_rejected(jm, tool):
    with pytest.raises(ValueError, match="nucleotide sequence with a protein"):
        jm.configure(tool, {}, {"asequence": LYS, "bsequence": DNA})


def test_dna_vs_dna_alignment_has_correct_note(jm):
    w = jm.configure("emboss.needle", {}, {"asequence": DNA, "bsequence": DNA[10:70]})["warnings"]
    assert not any("protein is expected" in x for x in w)
    assert any("EDNAFULL" in x for x in w)


# ---------------------------------------------------------------- pepinfo placeholder removal
def test_pepinfo_window_placeholders_removed():
    case = GOLD / "pepinfo" / "lysozyme_default"
    man = json.loads((case / "manifest.json").read_text())
    job = {"tool": "emboss.pepinfo", "out_dir": str(case.relative_to(ROOT)), "config": man["config"],
           "outputs": sorted(p.name for p in case.iterdir() if p.name.startswith(("graph", "outfile")))}
    p = exports.scientific_payload(job)
    kd = next(g for g in p["graphs"].values() if "Kyte" in g["title"])
    xs = [x for x, _ in kd["points"]]
    assert (xs[0], xs[-1], len(xs), kd["placeholders_removed"]) == (5, 144, 140, 8)
    # first full window = residues 1..9 of P61626 (MKALIVLGL): Kyte & Doolittle mean = 19.5 / 9
    assert kd["points"][0][1] == pytest.approx(19.5 / 9, abs=1e-6)
    assert any("placeholders" in n for n in p["notes"])


# ---------------------------------------------------------------- private demo access control
def _serve(monkeypatch, password):
    import threading
    from http.server import ThreadingHTTPServer
    import server
    monkeypatch.setattr(server, "DEMO_PASSWORD", password)
    srv = ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, f"http://127.0.0.1:{srv.server_address[1]}"


def _get(url, auth=None):
    import base64
    import urllib.error
    import urllib.request
    req = urllib.request.Request(url)
    if auth:
        req.add_header("Authorization", "Basic " + base64.b64encode(auth.encode()).decode())
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            return r.status
    except urllib.error.HTTPError as e:
        return e.code


def test_demo_password_required_when_set(monkeypatch):
    srv, base = _serve(monkeypatch, "s3cret-demo")
    try:
        assert _get(base + "/api/tools") == 401
        assert _get(base + "/api/tools", "hoca:wrong") == 401
        assert _get(base + "/api/tools", "hoca:s3cret-demo") == 200
        assert _get(base + "/", "x:s3cret-demo") == 200
    finally:
        srv.shutdown()


def test_no_password_means_local_only(monkeypatch):
    import server
    monkeypatch.setattr(server, "DEMO_PASSWORD", "")
    with pytest.raises(SystemExit, match="REA_DEMO_PASSWORD"):
        server.main(["--host", "0.0.0.0", "--port", "0", "--no-browser"])


@pytest.mark.skipif(not E.available("needle"), reason="EMBOSS reference binaries not built")
def test_dna_alignment_with_explicit_protein_matrix_is_flagged(jm):
    w = jm.configure("emboss.needle", {"datafile": "EBLOSUM62"}, {"asequence": DNA, "bsequence": DNA[10:70]})["warnings"]
    assert any("explicitly chosen matrix EBLOSUM62" in x for x in w)


@pytest.mark.parametrize("seq,bad", [("MKBZXAVLLGKRWYAEELLKKAGHHS", "BXZ"), ("MKVLAUGIWSTRDEKLLA", "U"),
                                     ("MKVLA*AGIWSTRDEKLLA", "*")])
def test_pepinfo_rejects_residues_missing_from_hydropathy_tables(jm, seq, bad):
    with pytest.raises(ValueError, match=f"contains {re.escape(bad)}$"):
        jm.configure("emboss.pepinfo", {}, {"sequence": seq})
    assert jm.configure("emboss.pepinfo", {}, {"sequence": "MKVLAAGIWSTRDEKLLA*"})["config"]   # terminal stop ok


@pytest.mark.skipif(not E.available("pepinfo"), reason="EMBOSS reference binaries not built")
def test_emboss_error_with_exit_code_zero_is_a_failure(jm, monkeypatch):
    # bypass the pre-check to reproduce EMBOSS' own behaviour: "Error: ... couldn't find key B", exit code 0
    real = jm.configure

    def no_precheck(tool, params, inputs):
        prep = real(tool, params, {"sequence": "MKVLAAGIWSTRDEKLLA"})
        prep["inputs"]["sequence"] = ">q\nMKBVLAAGIWSTRDEKLLA\n"
        return prep
    monkeypatch.setattr(jm, "configure", no_precheck)
    job = jm.wait(jm.submit("emboss.pepinfo", {}, {"sequence": "x"})["id"])
    assert job["status"] == "failed" and "couldn't find key B" in job["error"]
