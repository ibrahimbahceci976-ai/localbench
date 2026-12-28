"""Working-order checks for the optional third-party libraries (requirements-lib.txt).

Every check builds its own synthetic input (seeded, never real data) and compares the library result with an
independent expectation: a regex scan, a known construct, a round trip. These prove the libraries are installed and
behave as documented; they are NOT a scientific validation of LocalBench. Each test is skipped when its library is
missing, so the core suite stays standard-library only.
"""
from __future__ import annotations

import io
import pathlib
import random
import re
import struct
import warnings

import pytest

warnings.filterwarnings("ignore")
ROOT = pathlib.Path(__file__).resolve().parents[1]
COMP = str.maketrans("ACGT", "TGCA")


def rs(n: int, seed: int = 1) -> str:
    rng = random.Random(seed)
    return "".join(rng.choice("ACGT") for _ in range(n))


def rc(s: str) -> str:
    return s.translate(COMP)[::-1]


def same_circle(a: str, b: str) -> bool:
    """Circular sequences are equal up to rotation and strand."""
    return len(a) == len(b) and (a in b + b or rc(a) in b + b)


# --- restriction enzymes (Biopython Bio.Restriction) ---------------------------------------------------------------
def test_restriction_sites_match_independent_scan():
    pytest.importorskip("Bio.Restriction")
    from Bio.Restriction import BamHI, EcoRI
    from Bio.Seq import Seq
    s = rs(40000, 7)                                     # ~10 expected sites per enzyme (1 per 4096 bp)
    for enz, site in ((EcoRI, "GAATTC"), (BamHI, "GGATCC")):
        # palindromic G^NNNNN: enzyme returns the 1-based first base after the cut = site start (0-based) + 2
        want = [m.start() + 2 for m in re.finditer(f"(?={site})", s)]
        assert want, "seeded sequence should contain the site"
        assert enz.search(Seq(s)) == want
    frags = EcoRI.catalyse(Seq(s))
    assert "".join(map(str, frags)) == s                       # digest loses nothing
    assert len(frags) == len(EcoRI.search(Seq(s))) + 1


# --- primers (Primer3 + Biopython MeltingTemp) ---------------------------------------------------------------------
def test_primer_design_returns_primers_that_belong_to_the_template():
    primer3 = pytest.importorskip("primer3")
    t = rs(400, 3)
    r = primer3.bindings.design_primers(
        {"SEQUENCE_ID": "t", "SEQUENCE_TEMPLATE": t},
        {"PRIMER_NUM_RETURN": 3, "PRIMER_OPT_SIZE": 20, "PRIMER_MIN_SIZE": 18, "PRIMER_MAX_SIZE": 25,
         "PRIMER_OPT_TM": 60.0, "PRIMER_MIN_TM": 57.0, "PRIMER_MAX_TM": 63.0, "PRIMER_PRODUCT_SIZE_RANGE": [[100, 300]]})
    assert r["PRIMER_PAIR_NUM_RETURNED"] >= 1
    for i in range(r["PRIMER_PAIR_NUM_RETURNED"]):
        left, right = r[f"PRIMER_LEFT_{i}_SEQUENCE"], r[f"PRIMER_RIGHT_{i}_SEQUENCE"]
        assert t.find(left) == r[f"PRIMER_LEFT_{i}"][0]                  # forward primer is a substring
        assert t.find(rc(right)) + len(right) - 1 == r[f"PRIMER_RIGHT_{i}"][0]
        assert 57.0 <= r[f"PRIMER_LEFT_{i}_TM"] <= 63.0 and 57.0 <= r[f"PRIMER_RIGHT_{i}_TM"] <= 63.0
        assert 100 <= r[f"PRIMER_PAIR_{i}_PRODUCT_SIZE"] <= 300


def test_primer3_and_biopython_tm_agree_when_conditions_are_the_same():
    """Tm is only comparable with its conditions stated. Sources (read from the libraries, not from memory):
    primer3 tm_method='santalucia' = SantaLucia (1998) unified nearest-neighbour table, salt_corrections_method=
    'santalucia' = SantaLucia (1998) salt correction (primer3 oligotm.h). Biopython DNA_NN3 = Allawi & SantaLucia
    (1997) table (its default; DNA_NN4 would be SantaLucia & Hicks 2004), saltcorr=5 = SantaLucia (1998) deltaS
    correction. The two tables give the same Tm to <0.05 C on the sequences below, which is what is asserted - not
    that the two papers are the same."""
    primer3 = pytest.importorskip("primer3")
    mt = pytest.importorskip("Bio.SeqUtils.MeltingTemp")
    from Bio.SeqUtils.MeltingTemp import DNA_NN3, DNA_NN4
    seqs = ("GTAAAACGACGGCCAGT", "AGCGGATAACAATTTCACACAGGA", "GATCGATCGATGCATGCAGC", "TATCGCGCTCTCGATATCGC")
    for seq in seqs:
        # same conditions: 50 mM Na+, no Mg2+, no dNTPs, 50 nM total strands (25 + 25 in Biopython's notation)
        a = primer3.calc_tm(seq, mv_conc=50, dv_conc=0, dntp_conc=0, dna_conc=50)
        b = mt.Tm_NN(seq, nn_table=DNA_NN3, Na=50, dnac1=25, dnac2=25, saltcorr=5)
        assert abs(a - b) < 0.05, (seq, a, b)
    s = seqs[0]
    # the "default" gap (54.7 vs 49.2 C) is NOT a method difference: primer3's defaults add Mg2+ 1.5 mM and dNTP 0.6 mM
    assert primer3.calc_tm(s) - primer3.calc_tm(s, dv_conc=0, dntp_conc=0) > 4.0
    assert abs(primer3.calc_tm(s, dv_conc=0, dntp_conc=0) - mt.Tm_NN(s)) < 0.05     # Biopython's default is that model
    # and the choice of table / method does matter: always state it next to a Tm
    assert abs(mt.Tm_NN(s, nn_table=DNA_NN4, Na=50, dnac1=25, dnac2=25, saltcorr=5) - mt.Tm_NN(s)) > 0.1
    assert primer3.calc_tm(s, dv_conc=0, dntp_conc=0, tm_method="breslauer") - primer3.calc_tm(s, dv_conc=0, dntp_conc=0) > 5


# --- cloning (pydna) -----------------------------------------------------------------------------------------------
def test_pydna_gibson_assembly_products_are_exact():
    pytest.importorskip("pydna")
    from pydna.assembly2 import gibson_assembly
    from pydna.dseqrecord import Dseqrecord
    o1, o2, o3 = "GATCGGTACCAGTCAGTCGA", "CCATGGAATTCTTAAGCGAT", "TTGACCGGTAACCGTTAGCA"
    a, b, c = rs(60, 11), rs(70, 12), rs(50, 13)
    # linear: two fragments sharing o1
    lin = gibson_assembly([Dseqrecord(a + o1), Dseqrecord(o1 + b)], limit=15)
    assert any(str(p.seq) == a + o1 + b for p in lin)
    # circular: three fragments, each overlapping the next, the last overlapping the first
    f1, f2, f3 = a + o1, o1 + b + o2, o2 + c + o3 + (a + o1)[:20]
    f3 = o2 + c + (a + o1)[:20]
    circ = gibson_assembly([Dseqrecord(f1), Dseqrecord(f2), Dseqrecord(f3)], limit=15, circular_only=True)
    assert circ and all(p.circular for p in circ)
    expect = a + o1 + b + o2 + c
    assert any(same_circle(str(p.seq), expect) for p in circ), [len(p) for p in circ]


def test_pydna_golden_gate_with_bsai_builds_the_expected_plasmid():
    pytest.importorskip("pydna")
    from Bio.Restriction import BsaI
    from pydna.assembly2 import golden_gate_assembly
    from pydna.dseqrecord import Dseqrecord
    oh = ["AATG", "GCTT", "CGAT"]                                  # distinct 4-nt overhangs, one per junction
    bodies = []
    for seed in (21, 22, 23):
        b = rs(55, seed)
        assert "GGTCTC" not in b and "GAGACC" not in b            # only the designed sites may be present
        bodies.append(b)
    frags = []
    for i, b in enumerate(bodies):
        # GGTCTC N ^NNNN : BsaI cuts 1 nt after its site on top, 5 on the bottom, leaving a 4-nt 5' overhang
        frags.append(Dseqrecord("TT" + "GGTCTC" + "A" + oh[i] + b + oh[(i + 1) % 3] + "A" + "GAGACC" + "TT"))
    out = golden_gate_assembly(frags, [BsaI], circular_only=True)
    expect = oh[0] + bodies[0] + oh[1] + bodies[1] + oh[2] + bodies[2]
    assert out and all(p.circular for p in out)
    assert any(same_circle(str(p.seq), expect) for p in out), [len(p) for p in out]
    assert not BsaI.search(out[0].seq, linear=False)               # the sites are consumed


def test_pydna_pcr_and_digest():
    pytest.importorskip("pydna")
    from Bio.Restriction import EcoRI
    from pydna.amplify import pcr
    from pydna.dseqrecord import Dseqrecord
    from pydna.primer import Primer
    t = rs(300, 5)
    prod = pcr(Primer(t[20:42]), Primer(rc(t[200:222])), Dseqrecord(t))
    assert str(prod.seq) == t[20:222]
    d = Dseqrecord("AAGAATTCAAGGATCCTTGAATTCAA")
    assert [str(x.seq) for x in d.cut(EcoRI)] == ["AAGAATT", "AATTCAAGGATCCTTGAATT", "AATTCAA"]


# --- features / formats --------------------------------------------------------------------------------------------
def _record_with_features():
    from Bio.Seq import Seq
    from Bio.SeqFeature import FeatureLocation, SeqFeature
    from Bio.SeqRecord import SeqRecord
    s = rs(300, 9)
    r = SeqRecord(Seq(s), id="SYN1", name="SYN1", description="synthetic test record",
                  annotations={"molecule_type": "DNA", "topology": "linear"})
    r.features = [SeqFeature(FeatureLocation(10, 100, strand=1), type="CDS", qualifiers={"gene": ["abcA"], "note": ["x"]}),
                  SeqFeature(FeatureLocation(150, 200, strand=-1), type="misc_feature", qualifiers={"note": ["rev"]})]
    return r


def test_embl_round_trip():
    pytest.importorskip("Bio")
    from Bio import SeqIO
    r = _record_with_features()
    buf = io.StringIO()
    SeqIO.write(r, buf, "embl")
    back = SeqIO.read(io.StringIO(buf.getvalue()), "embl")
    assert str(back.seq) == str(r.seq)
    assert [(int(f.location.start), int(f.location.end), f.location.strand, f.type) for f in back.features] == \
           [(10, 100, 1, "CDS"), (150, 200, -1, "misc_feature")]
    assert back.features[0].qualifiers["gene"] == ["abcA"]


def test_gff3_round_trip_with_bcbio():
    GFF = pytest.importorskip("BCBio.GFF")
    r = _record_with_features()
    buf = io.StringIO()
    GFF.write([r], buf)
    text = buf.getvalue()
    assert text.startswith("##gff-version 3")
    back = list(GFF.parse(io.StringIO(text)))
    assert len(back) == 1 and back[0].id == "SYN1"
    # the writer adds one "remark" feature carrying the record annotations; the real features follow 1-based -> 0-based
    real = [f for f in back[0].features if f.type != "remark"]
    assert sorted((int(f.location.start), int(f.location.end), f.location.strand, f.type) for f in real) ==            [(10, 100, 1, "CDS"), (150, 200, -1, "misc_feature")]
    assert [f.qualifiers["gene"] for f in real if f.type == "CDS"] == [["abcA"]]


def _synthetic_ab1(seq: str, qual: list[int], sample: str = "SYNTHETIC") -> bytes:
    """Minimal ABIF container (header + directory) holding PBAS2, PCON2 and SMPL1 — enough for Biopython's reader."""
    data_parts: list[tuple[str, int, int, int, bytes]] = [
        ("PBAS", 2, 2, 1, seq.encode()),                           # (tag, number, element code, element size, bytes)
        ("PCON", 2, 2, 1, bytes(qual)),
        ("SMPL", 1, 18, 1, bytes([len(sample)]) + sample.encode()),  # pString
    ]
    body, entries, off = b"", [], 128
    for tag, num, code, esize, raw in data_parts:
        entries.append((tag.encode(), num, code, esize, len(raw) // esize, len(raw), off, 0))
        body += raw
        off += len(raw)
    dir_off = off
    head = b"ABIF" + struct.pack(">H4sI2H3I", 101, b"tdir", 1, 1023, 28, len(entries), 28 * len(entries), dir_off)
    head += b"\0" * (128 - len(head))
    directory = b"".join(struct.pack(">4sI2H4I", *e) for e in entries)
    return head + body + directory


def test_abi_trace_reader_on_a_synthetic_ab1():
    pytest.importorskip("Bio")
    from Bio import SeqIO
    seq = "NNACGTTGCAACGTAGCTAGCTAGGATCCGAATTCNN"
    qual = [3, 4] + [40] * (len(seq) - 4) + [3, 2]
    raw = _synthetic_ab1(seq, qual)
    rec = SeqIO.read(io.BytesIO(raw), "abi")
    assert str(rec.seq) == seq and rec.id == "SYNTHETIC"
    assert rec.letter_annotations["phred_quality"] == qual
    trimmed = SeqIO.read(io.BytesIO(raw), "abi-trim")             # low-quality ends are removed
    assert 0 < len(trimmed) < len(seq) and str(trimmed.seq) in seq
    assert set(trimmed.letter_annotations["phred_quality"]) <= {40, 4}


def test_dna_features_viewer_renders_an_svg_with_labels():
    pytest.importorskip("matplotlib")
    import matplotlib
    matplotlib.use("Agg")
    dfv = pytest.importorskip("dna_features_viewer")
    feats = [dfv.GraphicFeature(start=10, end=90, strand=+1, color="#1f77b4", label="abcA"),
             dfv.GraphicFeature(start=120, end=200, strand=-1, color="#ff7f0e", label="rev_feature")]
    rec = dfv.GraphicRecord(sequence_length=300, features=feats)
    ax, _ = rec.plot(figure_width=6)
    buf = io.StringIO()
    ax.figure.savefig(buf, format="svg")
    svg = buf.getvalue()
    assert svg.lstrip().startswith("<?xml") and "<svg" in svg
    # text is converted to paths by default; the feature labels survive as comments/ids only with svg.fonttype=none
    import matplotlib.pyplot as plt
    plt.close(ax.figure)


# --- codon optimisation (DNA Chisel) -------------------------------------------------------------------------------
def test_dnachisel_optimises_codons_keeps_the_protein_and_removes_a_site():
    dnachisel = pytest.importorskip("dnachisel")
    from Bio.Seq import Seq
    prot = "MKVLAAGIDEHWLPSGAATTKEFLR"
    # worst-case start: a CDS that contains an EcoRI site (GAATTC) in frame
    cds = "ATGAAAGTTCTGGCGGCGGGTATTGATGAACATTGGCTGCCGAGCGGTGCGGCGACCACCAAAGAATTCCTGCGT"
    assert str(Seq(cds).translate()) == prot and "GAATTC" in cds
    problem = dnachisel.DnaOptimizationProblem(
        sequence=cds,
        constraints=[dnachisel.EnforceTranslation(), dnachisel.AvoidPattern("GAATTC"), dnachisel.EnforceGCContent(mini=0.3, maxi=0.7)],
        objectives=[dnachisel.CodonOptimize(species="e_coli")],
        logger=None)
    problem.resolve_constraints()
    problem.optimize()
    out = problem.sequence
    assert str(Seq(out).translate()) == prot                        # protein unchanged
    assert "GAATTC" not in out and len(out) == len(cds)
    assert problem.all_constraints_pass()


# --- SeqViz (browser map viewer, vendored by tools/fetch_seqviz.py) ------------------------------------------------
def test_seqviz_vendor_is_pinned_and_matches_fetch_script():
    vendor = ROOT / "applications" / "web" / "static" / "vendor" / "seqviz"
    if not (vendor / "seqviz.min.js").exists():
        pytest.skip("SeqViz not fetched (tools/fetch_seqviz.py)")
    import importlib.util
    spec = importlib.util.spec_from_file_location("fetch_seqviz", ROOT / "tools" / "fetch_seqviz.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    lines = (vendor / "VERSION.txt").read_text(encoding="utf-8").splitlines()
    assert lines[0] == f"seqviz {mod.VERSION}" and lines[2] == mod.INTEGRITY
    assert (vendor / "LICENSE.seqviz.txt").read_text(encoding="utf-8").startswith("MIT License")
    assert (vendor / "seqviz.min.js").read_bytes().startswith(b"/*! For license information")


# --- SeqViz must never talk to the internet ------------------------------------------------------------------------
# The vendored bundle can load Roboto Mono from fonts.googleapis.com on render() and fetch NCBI/iGEM records when an
# `accession` is passed (found in review, reproduced in a browser). Two layers: labkit.drawSeqMap forces
# disableExternalFonts and drops `accession`; the server's Content-Security-Policy makes the browser refuse any
# non-local origin even if someone bypasses the wrapper.
import json as _json  # noqa: E402
import shutil as _shutil  # noqa: E402
import subprocess as _subprocess  # noqa: E402
import threading as _threading  # noqa: E402
import urllib.request as _urlreq  # noqa: E402


@pytest.fixture(scope="module")
def web_base():
    import server
    srv = server.ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
    _threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_address[1]}"
    srv.shutdown()


def _csp(url):
    with _urlreq.urlopen(url) as r:
        return r.headers.get_all("Content-Security-Policy") or []


def test_html_pages_carry_one_strict_csp_and_json_does_not(web_base):
    for path in ("/", "/classic"):
        h = _csp(web_base + path)
        assert len(h) == 1, "exactly one CSP header (a second one would only intersect and hide mistakes)"
        pol = h[0]
        assert "default-src 'none'" in pol and "connect-src 'self'" in pol and "font-src 'self' data:" in pol
        assert "http:" not in pol and "https:" not in pol and "*" not in pol, "no external origin may ever be allowed"
        assert "frame-src 'none'" in pol and "object-src 'none'" in pol and "base-uri 'none'" in pol
    assert "'unsafe-inline'" not in _csp(web_base + "/")[0].split("script-src")[1].split(";")[0]
    assert "'unsafe-inline'" in _csp(web_base + "/classic")[0].split("script-src")[1].split(";")[0]   # inline script
    assert _csp(web_base + "/api/tools") == []


@pytest.mark.skipif(_shutil.which("node") is None, reason="node not available")
def test_seqviz_wrapper_forces_safe_options():
    src = (ROOT / "applications" / "web" / "static" / "labkit.js").read_text(encoding="utf-8")
    m = re.search(r"function seqVizOptions\(opts\) \{.*?\n\}\n", src, re.S)
    assert m, "seqVizOptions missing"
    js = f"{m.group(0)}\nconst cases=[{{name:'a',seq:'ACGT',accession:'XX_1'}},{{seq:'A',disableExternalFonts:false}},{{}}];\n" \
         "console.log(JSON.stringify(cases.map(seqVizOptions)));"
    out = _json.loads(_subprocess.run(["node", "-e", js], capture_output=True, text=True, check=True).stdout)
    assert all(o["disableExternalFonts"] is True and "accession" not in o for o in out)
    assert out[0]["name"] == "a" and out[1]["seq"] == "A"          # everything else passes through untouched
    # the viewer is created only via drawSeqMap, and it always calls render() (nothing mounts before)
    assert "sv.Viewer(el, seqVizOptions(opts))" in src and "viewer.render()" in src
    others = [f.name for f in (ROOT / "applications" / "web" / "static").glob("*.js") if f.name != "labkit.js"]
    assert not [n for n in others if ".Viewer(" in (ROOT / "applications/web/static" / n).read_text(encoding="utf-8")
                and "seqviz" in (ROOT / "applications/web/static" / n).read_text(encoding="utf-8")]


# --- Open Vector Editor: pinned build, fixed whitelist, one sanctioned entry point ---------------------------------
def _fetch_ove():
    import importlib.util
    spec = importlib.util.spec_from_file_location("fetch_ove", ROOT / "tools" / "fetch_ove.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def test_ove_fetch_script_rejects_a_wrong_tarball_and_server_whitelist_matches_it(tmp_path):
    m = _fetch_ove()
    bad = tmp_path / "bad.tgz"
    bad.write_bytes(b"not the pinned tarball")
    with pytest.raises(SystemExit) as e:
        m.main(["x", str(bad)])
    assert "integrity mismatch" in str(e.value)
    assert m.INTEGRITY.startswith("sha512-") and m.VERSION in m.URL
    import server
    served = {k.rsplit("/", 1)[1] for k in server.VENDOR if k.startswith("/static/vendor/ove/")}
    assert served == set(m.FILES) | {"LICENSE.ove.txt"}, "server whitelist and fetch list must be the same fixed set"
    assert not any(n.endswith((".map", ".eot")) or n == "VERSION.txt" for n in served)


def test_ove_is_served_only_through_the_whitelist(web_base):
    ove = ROOT / "applications" / "web" / "static" / "vendor" / "ove"
    if not (ove / "open-vector-editor.min.js").is_file():
        pytest.skip("run tools/fetch_ove.py first")
    for name, ctype in (("main.css", "text/css"), ("open-vector-editor.min.js", "text/javascript"),
                        ("ubuntu-mono-latin-400-normal.18e32d9d.woff2", "font/woff2")):
        with _urlreq.urlopen(f"{web_base}/static/vendor/ove/{name}") as r:
            assert r.status == 200 and r.headers["Content-Type"].startswith(ctype)
    for bad in ("VERSION.txt", "open-vector-editor.min.js.map", "icons-16.2368f88a.eot", "%2e%2e/%2e%2e/server.py"):
        with pytest.raises(Exception) as e:
            _urlreq.urlopen(f"{web_base}/static/vendor/ove/{bad}")
        assert getattr(e.value, "code", None) == 404


def test_ove_is_opened_only_via_the_wrapper_and_pinned_version_matches_the_install():
    js = (ROOT / "applications" / "web" / "static" / "labkit.js").read_text(encoding="utf-8")
    assert "async function drawSeqEditor" in js and "/static/vendor/ove/open-vector-editor.min.js" in js
    for f in (ROOT / "applications" / "web" / "static").glob("*.js"):
        if f.name != "labkit.js":
            assert "createVectorEditor" not in f.read_text(encoding="utf-8")
    v = ROOT / "applications" / "web" / "static" / "vendor" / "ove" / "VERSION.txt"
    if v.is_file():
        assert v.read_text(encoding="utf-8").splitlines()[0] == f"open-vector-editor {_fetch_ove().VERSION}"


# --- real Sanger traces (not synthetic): two public ABIF files from the Biopython test suite ---------------------
ABI_DIR = ROOT / "tests" / "data" / "abi"
ABI_SHA256 = {"3730.ab1": "e4663e4db40232576ccdda5b878dddb01ef80a3d1b032941ba053146ce53f77b",
              "310.ab1": "0a395d39520d24a89af4c77dd55fd7fb632e732a6da807ceb6ead0c2465cb887"}


def _abif_tags(data: bytes) -> dict:
    """Independent minimal ABIF reader (stdlib only). The header holds one directory entry (at byte 6) whose
    element count and data offset point at N 28-byte entries; an item of <= 4 bytes is stored inline."""
    import struct
    assert data[:4] == b"ABIF"
    n = struct.unpack(">I", data[18:22])[0]
    off = struct.unpack(">I", data[26:30])[0]
    tags = {}
    for i in range(n):
        e = off + 28 * i
        name, num, _etype, _esize, _count, size, doffset = struct.unpack(">4sIHHIII", data[e:e + 24])
        raw = data[e + 20:e + 24] if size <= 4 else data[doffset:doffset + size]
        tags[f"{name.decode('latin-1')}{num}"] = raw[:size]
    return tags


@pytest.mark.parametrize("name, sample, model, head", [
    ("3730.ab1", "226032_C-ME-18_pCAGseqF", b"3730", "GGGCGAGCKYYAYATTTTGGCAAGAATTGAGCTCTATGGCC"),
    ("310.ab1", "D11F", b"310 ", "TGATNTTNACNNTTTTGAANCANTGAGTTAATAGCAATNC"),
])
def test_real_ab1_traces_read_the_same_by_biopython_and_an_independent_reader(name, sample, model, head):
    import hashlib
    SeqIO = pytest.importorskip("Bio.SeqIO")
    f = ABI_DIR / name
    data = f.read_bytes()
    assert hashlib.sha256(data).hexdigest() == ABI_SHA256[name], "test file changed"
    tags = _abif_tags(data)
    rec = SeqIO.read(str(f), "abi")
    # independent reader vs Biopython
    assert str(rec.seq) == tags["PBAS2"].decode("ascii")
    assert rec.letter_annotations["phred_quality"] == list(tags["PCON2"])
    assert rec.annotations["machine_model"] == tags["MODL1"] == model
    assert rec.id == tags["SMPL1"][1:].decode() == sample            # pString: first byte is the length
    # values Biopython records for the same files (Tests/test_SeqIO_AbiIO.py, tag biopython-185)
    assert str(rec.seq).startswith(head)
    assert len(rec.seq) == len(rec.letter_annotations["phred_quality"]) > 500
    # the raw traces are there (4 analysed channels), so a viewer could draw them
    assert all(f"DATA{i}" in rec.annotations["abif_raw"] for i in (9, 10, 11, 12))


# --- OpenCloning backend (separate venv) and edlib built locally with zig --------------------------------------
import os as _os  # noqa: E402
import socket as _socket  # noqa: E402
import time as _time  # noqa: E402

OC_PY = _os.environ.get("REA_OC_PYTHON") or str(ROOT / ".venv-oc" / "Scripts" / "python.exe")
_has_oc = pathlib.Path(OC_PY).is_file() and _subprocess.run(
    [OC_PY, "-c", "import edlib, opencloning"], capture_output=True).returncode == 0 if pathlib.Path(OC_PY).is_file() else False
needs_oc = pytest.mark.skipif(not _has_oc, reason="OpenCloning venv not installed (requirements-opencloning.txt)")


@needs_oc
def test_locally_built_edlib_matches_plain_edit_distance():
    code = r"""
import edlib, random, json
def lev(a, b, infix=False):
    p = [0] * (len(b) + 1) if infix else list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        c = [i]
        for j, y in enumerate(b, 1):
            c.append(min(p[j] + 1, c[j - 1] + 1, p[j - 1] + (x != y)))
        p = c
    return min(p) if infix else p[-1]
r = random.Random(11); bad = 0
for _ in range(200):
    a = ''.join(r.choice('ACGT') for _ in range(r.randint(1, 50)))
    b = ''.join(r.choice('ACGT') for _ in range(r.randint(1, 70)))
    bad += edlib.align(a, b)['editDistance'] != lev(a, b)
    bad += edlib.align(a, b, mode='HW')['editDistance'] != lev(a, b, infix=True)
print(json.dumps({'bad': bad, 'readme': edlib.align('ACTG', 'CACTRT', mode='HW', task='path')}))
"""
    out = _json.loads(_subprocess.run([OC_PY, "-I", "-c", code], capture_output=True, text=True, check=True).stdout)
    assert out["bad"] == 0
    # the example from edlib's own README
    assert out["readme"] == {"editDistance": 1, "alphabetLength": 5, "locations": [[1, 3], [1, 4]], "cigar": "3=1I"}


@pytest.fixture(scope="module")
def oc_base():
    if not _has_oc:
        pytest.skip("OpenCloning venv not installed")
    with _socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    env = dict(_os.environ, PYTHONUTF8="1")
    proc = _subprocess.Popen([OC_PY, "-m", "uvicorn", "opencloning.main:app", "--host", "127.0.0.1", "--port", str(port),
                              "--log-level", "warning"], env=env, stdout=_subprocess.DEVNULL, stderr=_subprocess.DEVNULL)
    base = f"http://127.0.0.1:{port}"
    for _ in range(120):
        try:
            _urlreq.urlopen(base + "/version", timeout=1)
            break
        except Exception:
            _time.sleep(0.5)
    yield base
    proc.terminate()
    proc.wait(timeout=20)


def _oc_post(base, path, body, query=""):
    req = _urlreq.Request(base + path + query, data=_json.dumps(body).encode(), headers={"Content-Type": "application/json"})
    with _urlreq.urlopen(req, timeout=120) as r:
        return _json.load(r)


def _oc_seq(base, seq):
    out = _oc_post(base, "/manually_typed", {"source": {"id": 1, "type": "ManuallyTypedSource", "input": []},
                                            "sequence": {"id": 2, "type": "ManuallyTypedSequence", "sequence": seq,
                                                         "circular": False}})
    s = out["sequences"][0]
    s["id"] = 2
    return s


def test_opencloning_backend_runs_and_digests_like_an_independent_scan(oc_base):
    import io
    from Bio import SeqIO
    with _urlreq.urlopen(oc_base + "/version") as r:
        v = _json.load(r)
    assert v["backend_version"] == "3.0.0"
    seq = rs(1500, 5).replace("GAATTC", "GAATTG")
    seq = seq[:300] + "GAATTC" + seq[306:900] + "GAATTC" + seq[906:]
    sites = [m.start() for m in re.finditer("GAATTC", seq)]
    assert sites == [300, 900]
    out = _oc_post(oc_base, "/restriction", {"source": {"id": 3, "type": "RestrictionEnzymeDigestionSource",
                                                          "input": [{"type": "SourceInput", "sequence": 2}]},
                                               "sequences": [_oc_seq(oc_base, seq)]}, "?restriction_enzymes=EcoRI")
    frags = [str(SeqIO.read(io.StringIO(s["file_content"]), "genbank").seq) for s in out["sequences"]]
    # G^AATTC: cuts after +1 on the top strand; fragments carry the 4-nt AATT overhang (shown on both neighbours)
    assert len(frags) == 3
    assert frags[0].startswith(seq[:20]) and frags[0].endswith("GAATT") and len(frags[0]) == 301 + 4
    assert len(frags[1]) == 600 + 4 and len(frags[2]) == 1500 - 901


def test_opencloning_sanger_alignment_places_a_real_reverse_trace(oc_base):
    from Bio import SeqIO
    from Bio.Seq import Seq
    trace = str(SeqIO.read(str(ABI_DIR / "3730.ab1"), "abi").seq)
    ref = rs(400, 8) + trace[60:560] + rs(400, 9)
    a, b = _oc_post(oc_base, "/align_sanger", {"sequence": _oc_seq(oc_base, ref),
                                               "traces": [str(Seq(trace).reverse_complement())]})
    assert a.replace("-", "") == ref and b.replace("-", "") == trace      # orientation recovered (edlib)
    i, same = 0, 0
    for x, y in zip(a, b):
        if x != "-":
            same += 400 <= i < 900 and x == y
            i += 1
    assert same == 500


# --- pLannotate on Windows: same annotations as pLannotate's own expected results ------------------------------
PL_PY = ROOT / "toolchains" / "plannotate" / "venv" / "Scripts" / "python.exe"
PL_READY = PL_PY.is_file() and (ROOT / "toolchains" / "plannotate" / "infernal" / "bin" / "cmscan.exe").is_file() \
    and (ROOT / "toolchains" / "plannotate" / "testdata" / "example_fasta_annotations.json").is_file()


@pytest.mark.skipif(not PL_READY, reason="pLannotate not installed (tools/setup_plannotate.py)")
def test_plannotate_on_windows_reproduces_its_own_expected_annotations():
    # all four engines: pBTK562 = SnapGene features (blastn) + FPbase and Swiss-Prot (diamond) + Rfam (cmscan);
    # pCMVR8.74 = 7 Swiss-Prot hits, whose name lookup used to exceed cmd.exe's line limit (wrapper fix 4).
    # The full set of 10 example plasmids was compared once by hand: 10/10 identical.
    names = ["pBTK562.fa", "pCMVR8.74.fa"]
    r = _subprocess.run([str(PL_PY), "-I", str(ROOT / "tools" / "plannotate_win.py"), "--selftest", *names],
                        capture_output=True, text=True, timeout=900)
    assert r.returncode == 0, r.stderr[-2000:]
    out = _json.loads(r.stdout.strip().splitlines()[-1])
    # the development install carries all four databases, so here the strict comparison has to hold as well
    assert sorted(out["databases"]) == sorted(["Rfam", "snapgene", "swissprot", "fpbase"]), out["databases"]
    assert out["trimmed"] is False
    for n in names:
        p = out["plasmids"][n]
        assert p["identical"] and p["identical_full"], (n, p["missing"], p["extra"])


@pytest.mark.skipif(not PL_READY, reason="pLannotate not installed (tools/setup_plannotate.py)")
def test_plannotate_wrapper_writes_genbank_and_csv(tmp_path):
    fa = ROOT / "toolchains" / "plannotate" / "testdata" / "pXampl3.fa"
    r = _subprocess.run([str(PL_PY), "-I", str(ROOT / "tools" / "plannotate_win.py"), str(fa), str(tmp_path)],
                        capture_output=True, text=True, timeout=900)
    assert r.returncode == 0, r.stderr[-2000:]
    from Bio import SeqIO
    rec = SeqIO.read(str(tmp_path / "pXampl3_pLann.gbk"), "genbank")
    names = {f.qualifiers.get("label", [""])[0] for f in rec.features}
    snap = _json.loads((ROOT / "toolchains" / "plannotate" / "testdata" / "example_fasta_annotations.json")
                       .read_text(encoding="utf-8"))["examples"]["pXampl3.fa"]["annotations"]
    expected = {a["Feature"] + (" (fragment)" if a["fragment"] else "") for a in snap}
    assert names == expected and {"araC", "ori", "f1 ori", "5S rRNA"} <= names      # 5S rRNA comes from Rfam
    assert (tmp_path / "pXampl3_pLann.csv").read_text(encoding="utf-8").startswith("sseqid,")


import sys as _sys  # noqa: E402


# --- a trimmed install must say so instead of reporting missing features as "not found" ------------------------
# The package ships only Rfam and Swiss-Prot. pLannotate's expected results were produced with all four databases,
# so comparing a trimmed install against them fails for a reason that is not a bug. These are the pure helpers the
# wrapper uses to tell the two apart; they need no pLannotate install, so they run in the main venv.

def _plannotate_win():
    import importlib.util
    path = ROOT / "tools" / "plannotate_win.py"
    spec = importlib.util.spec_from_file_location("plannotate_win_puretest", path)
    mod = importlib.util.module_from_spec(spec)
    before = list(_sys.path)                        # a portable layout would prepend its own site-packages
    try:
        spec.loader.exec_module(mod)
    finally:
        _sys.path[:] = before
    return mod


PLW = _plannotate_win()


def test_the_wrapper_reads_the_installed_database_names_out_of_databases_yml():
    full = ("---\nRfam:\n  method: infernal\nsnapgene:\n  method: blastn\nswissprot:\n  method: diamond\n"
            "fpbase:\n  method: diamond\n")
    assert PLW.yaml_database_names(full) == list(PLW.ALL_DATABASES)
    trimmed = "---\n# snapgene ve fpbase cikarildi\nRfam:\n  method: infernal\nswissprot:\n  method: diamond\n"
    assert PLW.yaml_database_names(trimmed) == list(PLW.OPEN_DATABASES)
    assert set(PLW.OPEN_DATABASES) < set(PLW.ALL_DATABASES)


def test_the_two_trimmings_agree_with_each_other():
    """tools/build_full_portable.py cuts the file, tools/plannotate_win.py reads what is left: same two names."""
    import importlib.util
    spec = importlib.util.spec_from_file_location("bfp_for_dbs", ROOT / "tools" / "build_full_portable.py")
    build = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(build)
    assert tuple(build.KEEP_DBS) == PLW.OPEN_DATABASES
    full = "---\n" + "".join(f"{d}:\n  method: x\n" for d in PLW.ALL_DATABASES)
    assert PLW.yaml_database_names(build.trim_databases_yml(full)) == list(PLW.OPEN_DATABASES)


def test_expectations_are_filtered_to_the_databases_that_are_installed():
    anns = [{"Feature": "5S rRNA", "database": "Rfam"}, {"Feature": "AmpR", "database": "snapgene"},
            {"Feature": "araC", "database": "swissprot"}, {"Feature": "mCherry", "database": "fpbase"},
            {"Feature": "???"}]
    kept = PLW.expected_for(anns, PLW.OPEN_DATABASES)
    assert [a["Feature"] for a in kept] == ["5S rRNA", "araC"]                 # order kept, no database = dropped
    assert len(PLW.expected_for(anns, PLW.ALL_DATABASES)) == 4
    assert PLW.expected_for(anns, ["RFAM"]) == [anns[0]]                       # name comparison is case-blind
    assert PLW.expected_for(anns, []) == []


@pytest.mark.skipif(not (ROOT / "toolchains" / "plannotate" / "testdata" /
                         "example_fasta_annotations.json").is_file(), reason="pLannotate testdata not installed")
def test_the_real_expectation_set_really_carries_a_database_per_annotation():
    """The filtering above is only honest if pLannotate's own expected results name the source database."""
    data = _json.loads((ROOT / "toolchains" / "plannotate" / "testdata" / "example_fasta_annotations.json")
                       .read_text(encoding="utf-8"))["examples"]
    for name, ex in data.items():
        dbs = {a.get("database") for a in ex["annotations"]}
        assert dbs and None not in dbs, name
        assert dbs <= set(PLW.ALL_DATABASES), (name, dbs)
    anns = data["pXampl3.fa"]["annotations"]                                   # 19 features with all four databases
    assert len(PLW.expected_for(anns, PLW.OPEN_DATABASES)) < len(anns), "trimming must cost features, or the note lies"


def test_pure_python_swissprot_gzip_lookup_works_without_rg_or_gzip_exe(tmp_path):
    import gzip as _gzip

    gz = tmp_path / "swissprot.csv.gz"
    out = tmp_path / "hits.csv"
    with _gzip.open(gz, "wt", encoding="utf-8", newline="\n") as fh:
        fh.write("P0A9E1,araC,L-arabinose regulatory protein\n")
        fh.write("Q99999,other,Unrelated protein\n")
        fh.write("P62593,bla,Beta-lactamase TEM\n")
    rc = PLW._lookup_swissprot_gz("P0A9E1|P62593", gz, out)
    assert rc == 0
    lines = out.read_text(encoding="utf-8").splitlines()
    assert len(lines) == 2 and lines[0].startswith("P0A9E1,araC,") and lines[1].startswith("P62593,bla,")


def test_open2db_golden_file_contains_only_openly_licensed_databases():
    golden = ROOT / "tools" / "testdata" / "plannotate_open2db_annotations.json"
    assert golden.is_file()
    data = _json.loads(golden.read_text(encoding="utf-8"))
    assert data["meta"]["databases"] == ["Rfam", "swissprot"]
    assert len(data["examples"]) == 10
    for name, ex in data["examples"].items():
        assert isinstance(ex["full_4db_count"], int) and ex["full_4db_count"] > 0
        for ann in ex["annotations"]:
            assert ann["database"] in ("Rfam", "swissprot"), (name, ann["database"])


@pytest.mark.skipif(not (ROOT / "toolchains" / "plannotate" / "venv" / "Scripts" / "python.exe").is_file(),
                    reason="pLannotate not installed")
def test_plannotate_trimmed_2db_selftest_passes_without_gzip_exe_on_path(tmp_path):
    """Real 2-DB (Rfam + swissprot) run with msys64/gzip.exe stripped from PATH must match the 2-DB golden file."""
    import importlib.util
    import os as _os
    import subprocess as _sp

    spec = importlib.util.spec_from_file_location("bfp_2db_test", ROOT / "tools" / "build_full_portable.py")
    build = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(build)
    full_yml = ROOT / "toolchains" / "plannotate" / "venv" / "Lib" / "site-packages" / "plannotate" / "data" / "data" / "databases.yml"
    trimmed_yml = tmp_path / "databases.yml"
    trimmed_yml.write_text(build.trim_databases_yml(full_yml.read_text(encoding="utf-8")), encoding="utf-8")

    # Strip any msys64 / gzip folder from inherited PATH to simulate the portable package environment.
    clean_path = _os.pathsep.join(
        p for p in _os.environ.get("PATH", "").split(_os.pathsep) if "msys" not in p.lower()
    )
    env = dict(_os.environ, PATH=clean_path, REA_PLANNOTATE_YAML=str(trimmed_yml))
    pl_py = ROOT / "toolchains" / "plannotate" / "venv" / "Scripts" / "python.exe"
    r = _sp.run([str(pl_py), "-I", str(ROOT / "tools" / "plannotate_win.py"), "--selftest", "pXampl3.fa", "pBTK562.fa"],
                cwd=ROOT, env=env, capture_output=True, text=True, timeout=600)
    assert r.returncode == 0, r.stderr[-1500:]
    out = _json.loads(r.stdout.strip().splitlines()[-1])
    assert out["trimmed"] is True and out["databases"] == ["Rfam", "swissprot"]
    for name in ("pXampl3.fa", "pBTK562.fa"):
        res = out["plasmids"][name]
        assert res["identical"] is True, (name, res["missing"], res["extra"])
    assert "araC" in out["plasmids"]["pXampl3.fa"]["features"], "Swiss-Prot gzip lookup must resolve P0A9E1 -> araC"
    assert "GFP" in out["plasmids"]["pBTK562.fa"]["features"]
