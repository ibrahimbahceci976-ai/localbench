"""P0 — safe file experience: FASTA edge cases, GenBank, SnapGene (read-only), field accounting, originals untouched."""
import hashlib
import json
import pathlib
import shutil
import struct
import subprocess

import pytest

from localbench import formats as F
from localbench import seqio

FIX = pathlib.Path(__file__).parent / "fixtures"
STATIC = pathlib.Path(__file__).resolve().parents[1] / "applications" / "web" / "static"
try:
    import Bio  # noqa: F401
    HAS_BIO = True
except ImportError:
    HAS_BIO = False


def read(name):
    return F.read_file(name, (FIX / name).read_bytes())


# ---------------------------------------------------------------- FASTA
def test_multi_fasta_duplicates_empty_and_types():
    r = read("multi_edge.fasta")
    ids = [(x["id"], x["type"], x["length"]) for x in r["records"]]
    assert ids == [("seqA", "dna", 30), ("seqA__2", "protein", 23), ("empty_record", "invalid", 0),
                   ("peptide_short", "ambiguous", 7), ("bad", "invalid", 6)]
    assert r["records"][1]["header"] == "seqA duplicate header, protein"        # original header unchanged
    assert any("duplicate header 'seqA'" in w for w in r["warnings"])
    assert any("mixes nucleotide and protein" in w for w in r["warnings"])
    assert any("has no sequence" in e for e in r["errors"])                      # nothing silently dropped
    assert any("invalid characters: ı" in e for e in r["errors"])               # Turkish dotless i not upper-cased


def test_malformed_preamble_is_reported():
    r = read("preamble.fasta")
    assert r["format"] == "fasta"
    assert any("before the first '>'" in e for e in r["errors"])
    assert "1 line(s) before the first header" in r["fields"]["lost"]


@pytest.mark.parametrize("data", [b"\xef\xbb\xbf>x\nACGT\n", b">x\rACGT\r", b">x\r\nACGT\r\n"])
def test_bom_and_line_endings(data):
    r = F.read_file("x.fa", data)
    assert [(x["id"], x["sequence"]) for x in r["records"]] == [("x", "ACGT")]
    assert seqio.parse_fasta(data.decode("utf-8")) == [("x", "ACGT")]


def test_seqio_does_not_uppercase_turkish_letters():
    for bad in ("MKVıLA", ">p\nmkvıla\n"):
        with pytest.raises(ValueError, match="invalid characters"):
            seqio.check_alphabet(seqio.parse_fasta(bad), "protein")


def test_binary_and_empty_files():
    assert F.read_file("x.bin", b"\x00\x01\x02garbage")["format"] == "binary"
    assert F.read_file("x.bin", b"\x00\x01")["errors"]
    assert "file is empty" in F.read_file("x.fa", b"   \n")["errors"]


def test_original_bytes_untouched_and_hashed(tmp_path):
    src = tmp_path / "in.gb"
    shutil.copy(FIX / "ptest_synthetic.gb", src)
    before = src.read_bytes()
    r = F.read_file(src.name, before)
    F.write_genbank(r["records"])
    F.write_fasta(r["records"])
    assert src.read_bytes() == before
    assert r["file"]["sha256"] == hashlib.sha256(before).hexdigest()


# ---------------------------------------------------------------- GenBank
def test_genbank_fields_and_report():
    r = read("ptest_synthetic.gb")
    assert r["errors"] == []
    rec = r["records"][0]
    assert rec["circular"] and rec["length"] == 60 and rec["type"] == "dna"
    f = {x["qualifiers"][0][1]: x for x in rec["features"]}
    assert f["site A"]["location"] == {"raw": "3..12", "strand": 1, "start": 3, "end": 12, "simple": True}
    assert ["note", "a long note that wraps over two lines"] in f["site A"]["qualifiers"]
    assert f["orf1"]["location"]["strand"] == -1 and ["translation", "MKVLAAGI"] in f["orf1"]["qualifiers"]
    assert f["split"]["location"]["simple"] is False
    assert any("COMMENT" in u and "REFERENCE" in u for u in r["fields"]["unsupported"])
    assert any("join/order" in w for w in r["warnings"])


def test_genbank_roundtrip_is_lossless_for_supported_fields():
    a = read("ptest_synthetic.gb")["records"][0]
    text, rep = F.write_genbank([a])
    b = F.read_file("again.gb", text.encode())["records"][0]
    for k in ("sequence", "features", "circular", "description"):
        assert a[k] == b[k], k
    assert a["annotations"]["raw_blocks"] == b["annotations"]["raw_blocks"]
    assert rep["lost"] == []


def test_fasta_export_reports_losses():
    a = read("ptest_synthetic.gb")["records"][0]
    text, rep = F.write_fasta([a])
    assert text.startswith(">pTEST synthetic test plasmid")
    assert {"features (FASTA cannot store them)", "circular topology"} <= set(rep["lost"])


@pytest.mark.skipif(not HAS_BIO, reason="Biopython not installed (second reference)")
def test_genbank_reader_matches_biopython():
    """Second reference: Biopython's GenBank parser on the same fixture."""
    from Bio import SeqIO
    bio = SeqIO.read(FIX / "ptest_synthetic.gb", "genbank")
    ours = read("ptest_synthetic.gb")["records"][0]
    assert str(bio.seq).upper() == ours["sequence"]
    assert bio.annotations["topology"] == "circular"
    assert len(bio.features) == len(ours["features"])
    for bf, of in zip(bio.features, ours["features"]):
        assert bf.type == of["key"]
        assert int(bf.location.start) + 1 == of["location"]["start"] and int(bf.location.end) == of["location"]["end"]
    assert bio.features[1].location.strand == -1 == ours["features"][1]["location"]["strand"]


# ---------------------------------------------------------------- SnapGene (.dna) — read-only via Biopython
def _pk(t, d):
    return bytes([t]) + struct.pack(">I", len(d)) + d


def snapgene_bytes(extra=b""):
    xml = (b'<?xml version="1.0"?><Features nextValidID="1"><Feature recentID="0" name="site A" '
           b'type="misc_feature" directionality="1"><Segment range="3-12" color="#ffffff" type="standard"/>'
           b'<Q name="note"><V text="synthetic"/></Q></Feature></Features>')
    return (_pk(0x09, b"SnapGene" + struct.pack(">HHH", 1, 15, 19)) + _pk(0x00, b"\x01" + b"ACGT" * 8)
            + _pk(0x0A, xml) + _pk(0x0D, b"\x00" * 8) + extra)


def test_snapgene_packet_walk_is_bounds_checked():
    assert [t for t, _ in F.snapgene_packets(snapgene_bytes())] == [0x09, 0x00, 0x0A, 0x0D]
    with pytest.raises(ValueError, match="beyond end"):
        F.snapgene_packets(snapgene_bytes()[:30])
    assert F.sniff("x.dna", snapgene_bytes()) == "snapgene"


@pytest.mark.skipif(not HAS_BIO, reason="Biopython not installed")
def test_snapgene_read_and_field_report():
    r = F.read_file("syn.dna", snapgene_bytes(_pk(0x42, b"zz")))
    assert r["errors"] == []
    rec = r["records"][0]
    assert rec["circular"] and rec["sequence"] == "ACGT" * 8 and rec["features"][0]["location"]["start"] == 3
    assert any("0x0D" in x for x in r["fields"]["unsupported"])
    assert any("0x42" in x for x in r["fields"]["unknown"])
    assert {"packet 0x0D", "packet 0x42"} <= set(r["fields"]["lost"])
    assert "malformed" in F.read_file("bad.dna", snapgene_bytes()[:40])["errors"][0]


# ---------------------------------------------------------------- Sanger trace (.ab1) — read-only preview
def test_ab1_is_sniffed_and_previewed_as_the_instrument_wrote_it():
    from localbench import abif
    from localbench.native import examples_data
    data = examples_data.sanger_demo_trace()
    assert F.sniff("ornek.ab1", data) == "abif"          # magic wins over the NUL bytes that follow it
    r = F.read_file("ornek.ab1", data)
    assert r["format"] == "abif" and r["errors"] == []
    rec = r["records"][0]
    # the preview must not re-call, trim or orient anything: the bases are the file's own PBAS channel
    assert rec["sequence"] == abif.read_trace(data)["sequence"] and rec["circular"] is False
    assert rec["annotations"]["molecule_type"] == "DNA" and rec["annotations"]["abif_version"] == 101
    # and it has to say so, otherwise an untrimmed read looks like a finished result
    assert any("raw base calls" in w and "Sanger panel" in w for w in r["warnings"])
    fr = abif.field_report(data, abif.read_trace(data))
    # the accounting is the reader's own, not prose written next to it (read_file adds its read-only line)
    assert set(fr["preserved"]) <= set(r["fields"]["preserved"])
    assert r["fields"]["unsupported"] == fr["unsupported"] and r["fields"]["lost"] == fr["lost"]
    assert any("read-only" in x for x in r["fields"]["preserved"])


def test_a_broken_ab1_is_reported_not_guessed():
    from localbench.native import examples_data
    data = examples_data.sanger_demo_trace()
    r = F.read_file("kesik.ab1", data[:120])
    assert r["format"] == "abif" and r["records"] == []
    assert any("could not be read" in e for e in r["errors"])
    assert any("not a readable ABIF trace" in x for x in r["fields"]["unsupported"])


@pytest.mark.skipif(shutil.which("node") is None, reason="node not available")
def test_the_ab1_preview_messages_are_translated_in_the_ui(tmp_path):
    """The preview warning and error are written in English in formats.py; the file list shows trMsg() output,
    so an untranslated message would reach the user in English. The real table and the real strings are used,
    not copies of them: a reworded warning in either file must fail here."""
    from localbench.native import examples_data
    data = examples_data.sanger_demo_trace()
    src = (STATIC / "app.js").read_text(encoding="utf-8")
    table = src[src.index("const MSG_TR"):src.index("function trMsg")]
    warn = [w for w in F.read_file("o.ab1", data)["warnings"] if "Sanger" in w][0]
    err = F.read_file("k.ab1", data[:120])["errors"][0]
    js = tmp_path / "tr.js"
    js.write_text(table + """
function trMsg(s) {
  s = String(s ?? "");
  for (const [re, f] of MSG_TR) { const m = s.match(re); if (m) return f(...m); }
  return s;
}
const msgs = JSON.parse(process.argv[2]);   // argv[0] node, argv[1] this file
console.log(JSON.stringify(msgs.map(trMsg)));
""", encoding="utf-8")
    # node writes UTF-8; without encoding= Python would decode it with the Windows code page and the Turkish
    # letters would come back mangled, i.e. the test would fail on an output that is actually correct
    out = subprocess.run([shutil.which("node"), str(js), json.dumps([warn, err])],
                         capture_output=True, text=True, encoding="utf-8", check=True).stdout
    tr = json.loads(out)
    assert tr[0] != warn and "Sanger panelini" in tr[0]          # the warning is Turkish, not passed through
    assert tr[1] != err and tr[1].startswith("ABIF (.ab1) dosyası okunamadı:")
    assert err.split(": ", 1)[1] in tr[1]                        # the reader's own reason is kept verbatim


# ---------------------------------------------------------------- browser parser parity
@pytest.mark.skipif(shutil.which("node") is None, reason="node not available")
def test_browser_parser_line_endings_and_turkish_letters():
    js = f"""const T=require({json.dumps(str(STATIC / 'seqtools.js'))});
console.log(JSON.stringify({{cr:T.parseFasta('>x\\rAC\\rgt\\r>y\\rMM'), bom:T.parseFasta('\\uFEFF>z\\nAA'),
  tr:T.parseFasta('>t\\nmkvıla')[0].seq, bad:T.invalidChars(T.parseFasta('>t\\nmkvıla')[0].seq,'protein')}}));"""
    out = json.loads(subprocess.run(["node", "-e", js], capture_output=True, text=True, check=True,
                                    encoding="utf-8").stdout)
    assert [(r["name"], r["seq"]) for r in out["cr"]] == [("x", "ACGT"), ("y", "MM")]
    assert out["bom"][0]["name"] == "z"
    assert out["tr"] == "MKVıLA" and out["bad"] == ["ı"]


@pytest.mark.skipif(not HAS_BIO, reason="Biopython not installed")
def test_written_genbank_is_read_by_biopython_without_warnings():
    import warnings
    from io import StringIO
    from Bio import SeqIO
    text, _ = F.write_genbank(read("ptest_synthetic.gb")["records"])
    assert text.splitlines()[0][29:40].strip() == "60" and text.splitlines()[0][55:63].strip() == "circular"
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        rec = SeqIO.read(StringIO(text), "genbank")
    assert rec.annotations["topology"] == "circular" and len(rec.features) == 3


def test_atomic_write_survives_a_concurrent_reader(tmp_path):
    """Regression (2026-12-06): on Windows os.replace failed while a poller had job.json open -> job 'failed'."""
    import threading
    import time
    from localbench.fsutil import atomic_write_json
    f = tmp_path / "job.json"
    atomic_write_json(f, {"status": "running"})
    fh = open(f, "rb")
    threading.Thread(target=lambda: (time.sleep(0.15), fh.close()), daemon=True).start()
    atomic_write_json(f, {"status": "done"})
    assert json.loads(f.read_text(encoding="utf-8"))["status"] == "done"
